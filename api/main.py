# main.py
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict, Optional
from uuid import uuid4
import os, json, re
import requests
from datetime import date, datetime
import logging
import time
from pydantic import Field
import os
try:
    import redis
except Exception:
    redis = None
try:
    from prometheus_client import Counter, Histogram, generate_latest, CONTENT_TYPE_LATEST, CollectorRegistry
except Exception:
    Counter = None
    Histogram = None
    generate_latest = None
    CONTENT_TYPE_LATEST = 'text/plain; version=0.0.4; charset=utf-8'
    CollectorRegistry = None
try:
    from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
except Exception:
    retry = None
    stop_after_attempt = None
    wait_exponential = None
    retry_if_exception_type = None

# Basic logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# ----------------------------
# Paths & startup
# ----------------------------
APP_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(APP_DIR, "data")
os.makedirs(DATA_DIR, exist_ok=True)

JOBS_FILE = os.path.join(DATA_DIR, "jobs.json")
PROGRESS_FILE = os.path.join(DATA_DIR, "progress.json")

def read_json(path:str, default):
    if not os.path.exists(path):
        with open(path, "w") as f:
            json.dump(default, f)
        return default
    with open(path) as f:
        try:
            return json.load(f)
        except Exception:
            return default

def write_json(path:str, data):
    with open(path, "w") as f:
        json.dump(data, f, indent=2)

# Seed files if missing
read_json(JOBS_FILE, [])
read_json(PROGRESS_FILE, {
    "streak_days": 0,
    "quests_completed": 0,
    "xp": 0,
    "last_quest_date": None
})

# ----------------------------
# Constants
# ----------------------------
ROLES: Dict[str, List[str]] = {
    "IT Support / Help Desk": [
        "Active Directory","Group Policy","Windows 10","Windows 11","macOS","ServiceNow","Ticketing",
        "Printer troubleshooting","VPN","Outlook","O365","Intune","Jamf","SCCM","Remote Desktop"
    ],
    "NOC / SOC Tier 1": [
        "SIEM","Splunk","Elastic","Kibana","Log monitoring","Incident response","Runbooks",
        "Ticketing","On-call","TLS","Firewall","IDS","IPS"
    ],
    "QA Analyst / Business Analyst": [
        "Test cases","Test plan","Bug report","Jira","Agile","UAT","API testing","Postman",
        "SQL","Requirements gathering","Stakeholders","Acceptance criteria"
    ],
    "Junior Data Analyst": [
        "Excel","Pivot tables","VLOOKUP","JOIN","SQL","Python","Pandas","Matplotlib",
        "CSV","Dashboard","ETL","Data cleaning"
    ],
}

# “Search synonyms” used by /feeds/auto when user picks a role
ROLE_QUERY_SYNONYMS: Dict[str, List[str]] = {
    "IT Support / Help Desk": ["support","help desk","service desk","it support","desktop support","technical support"],
    "NOC / SOC Tier 1": ["noc","soc","security operations","network operations","monitoring","siem","splunk"],
    "QA Analyst / Business Analyst": ["qa","quality assurance","tester","test engineer","business analyst","ba","uat"],
    "Junior Data Analyst": ["data analyst","analyst","sql","junior analyst"],
}

# Known company → source “hints” for /feeds/auto
COMPANY_SOURCE_HINTS = {
    # greenhouse boards
    "cloudflare": {"source": "greenhouse", "board": "cloudflare"},
    "databricks": {"source": "greenhouse", "board": "databricks"},
    "datadog": {"source": "greenhouse", "board": "datadog"},
    "atlassian": {"source": "greenhouse", "board": "atlassian"},
    "airbnb": {"source": "greenhouse", "board": "airbnb"},
    "doordash": {"source": "greenhouse", "board": "doordash"},

    # lever companies
    "rippling": {"source": "lever", "company": "rippling"},
    "brex": {"source": "lever", "company": "brex"},
    "robinhood": {"source": "lever", "company": "robinhood"},
    "linear": {"source": "lever", "company": "linear"},
    "ramp": {"source": "lever", "company": "ramp"},
    "loom": {"source": "lever", "company": "loom"},
}

# User-Agent header to mimic a browser (some boards require it)
UA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    )
}

# Simple in-memory TTL cache decorator for fetch helpers
def ttl_cache(ttl: int = 60):
    def decorator(fn):
        cache = {}
        def wrapper(*args, **kwargs):
            key = (fn.__name__, args, tuple(sorted(kwargs.items())))
            now = time.time()
            entry = cache.get(key)
            if entry and (now - entry[0]) < ttl:
                return entry[1]
            val = fn(*args, **kwargs)
            cache[key] = (now, val)
            return val
        return wrapper
    return decorator

# Redis-backed cache helper (optional)
REDIS_URL = os.environ.get("REDIS_URL")
_redis_client = None
if REDIS_URL and redis:
    try:
        _redis_client = redis.from_url(REDIS_URL)
    except Exception:
        logger.exception("Failed to initialize Redis from %s", REDIS_URL)


def cached_fetch(key_prefix: str, ttl: int = 60):
    """Try Redis first (if configured), otherwise fallback to in-memory ttl_cache."""
    def decorator(fn):
        if _redis_client:
            def wrapper(*args, **kwargs):
                key = f"{key_prefix}:{args}:{sorted(kwargs.items())}"
                try:
                    val = _redis_client.get(key)
                    if val is not None:
                        # stored as JSON string
                        import json as _json
                        try:
                            CACHE_HITS.inc()
                        except Exception:
                            pass
                        return _json.loads(val)
                    else:
                        try:
                            CACHE_MISSES.inc()
                        except Exception:
                            pass
                except Exception:
                    # on any redis error, fallback to direct call
                    logger.exception("Redis get failed for key=%s", key)
                val = fn(*args, **kwargs)
                try:
                    import json as _json
                    _redis_client.setex(key, ttl, _json.dumps(val))
                except Exception:
                    logger.exception("Redis set failed for key=%s", key)
                return val
            return wrapper
        else:
            return ttl_cache(ttl)(fn)
    return decorator

# ----------------------------
# Models
# ----------------------------
class JobItem(BaseModel):
    id: Optional[str] = None
    company: str
    title: str
    location: str
    link: str
    status: str # Saved/Applied/Interview/Offer/Rejected
    next_action: str
    notes: str

class MatchRequest(BaseModel):
    role: str
    jd: str

class MatchResponse(BaseModel):
    found: List[str]
    missing: List[str]
    bullets: List[str]

class QuestCompleteRequest(BaseModel):
    role: str
    quest: str


# ----------------------------
# Feed models
# ----------------------------
class FeedItem(BaseModel):
    source: str
    company: str
    title: str
    location: Optional[str] = ""
    link: Optional[str] = ""
    gh_id: Optional[str] = None

class FeedResponse(BaseModel):
    items: List[FeedItem]

# ----------------------------
# App
# ----------------------------
app = FastAPI(title="DreamJob Studio API", version="0.2-polish")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


# Simple API key auth + rate limiting middleware
from fastapi import Request
from starlette.responses import JSONResponse

API_KEYS = os.environ.get("API_KEYS", "").split(";") if os.environ.get("API_KEYS") else []
RATE_LIMIT = int(os.environ.get("RATE_LIMIT_PER_MIN", "60"))


@app.middleware("http")
async def api_key_and_rate_limit(request: Request, call_next):
    # Allow health and metrics endpoints without keys
    path = request.url.path
    if path in ("/health", "/metrics"):
        return await call_next(request)

    key = request.headers.get("x-api-key")
    if API_KEYS and key not in API_KEYS:
        return JSONResponse({"detail": "Missing or invalid API key"}, status_code=401)

    # Rate limit by key or by IP if no key
    ident = key or request.client.host
    rl_key = f"rl:{ident}:{int(time.time() // 60)}"
    try:
        if _redis_client:
            cur = _redis_client.incr(rl_key)
            if cur == 1:
                _redis_client.expire(rl_key, 60)
            if cur > RATE_LIMIT:
                return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
        else:
            # naive in-memory fallback
            if not hasattr(app.state, "_rl_cache"):
                app.state._rl_cache = {}
            cache = app.state._rl_cache
            cur = cache.get(rl_key, 0) + 1
            cache[rl_key] = cur
            # not expiring fallback for simplicity in dev
            if cur > RATE_LIMIT:
                return JSONResponse({"detail": "Rate limit exceeded"}, status_code=429)
    except Exception:
        logger.exception("Rate limit check failed")

    response = await call_next(request)
    return response

# ----------------------------
# Helpers (Feeds)
# ----------------------------
@ttl_cache(ttl=60)
def gh_fetch(board: str) -> List[dict]:
    """Greenhouse (public board endpoint) with basic caching and UA header.

    Raises requests.RequestException / requests.HTTPError on failure so callers
    can translate into HTTP responses.
    """
    url = f"https://boards.greenhouse.io/{board}?format=json"
    # circuit breaker: simple in-memory fail counter
    cb_key = f"cb:gh:{board}"
    try:
        cb_state = getattr(gh_fetch, "_cb", {})
    except Exception:
        cb_state = {}
    fails = cb_state.get(cb_key, 0)
    if fails >= 5:
        raise requests.RequestException("circuit breaker open")

    try:
        r = requests.get(url, timeout=20, headers=UA_HEADERS)
    except requests.RequestException as e:
        logger.exception("Greenhouse network error for board=%s", board)
        if Counter:
            try:
                UPSTREAM_ERRORS.inc()
            except Exception:
                pass
        # increment circuit breaker fail count
        try:
            cb_state[cb_key] = cb_state.get(cb_key, 0) + 1
            gh_fetch._cb = cb_state
        except Exception:
            pass
        raise
    if r.status_code == 404:
        return []
    try:
        r.raise_for_status()
    except requests.HTTPError:
        logger.error("Greenhouse upstream error %s for board=%s", r.status_code, board)
        raise
    # reset circuit breaker on success
    try:
        gh_fetch._cb = getattr(gh_fetch, "_cb", {})
        gh_fetch._cb[cb_key] = 0
    except Exception:
        pass
    data = r.json() or {}
    out: List[dict] = []
    for job in data.get("jobs", []):
        out.append({
            "source": "greenhouse",
            "company": board,
            "title": job.get("title", ""),
            "location": (job.get("location") or {}).get("name", ""),
            "link": job.get("absolute_url", "")
        })
    return out


# Prometheus metrics using a dedicated registry to avoid duplicate registration
if Counter and Histogram and CollectorRegistry:
    _metrics_registry = CollectorRegistry()
    REQUEST_COUNT = Counter('dj_requests_total', 'Total HTTP requests', registry=_metrics_registry)
    REQUEST_LATENCY = Histogram('dj_request_latency_seconds', 'Request latency', registry=_metrics_registry)
    CACHE_HITS = Counter('dj_cache_hits_total', 'Cache hits', registry=_metrics_registry)
    CACHE_MISSES = Counter('dj_cache_misses_total', 'Cache misses', registry=_metrics_registry)
    UPSTREAM_ERRORS = Counter('dj_upstream_errors_total', 'Upstream fetch errors', registry=_metrics_registry)


@app.get('/metrics')
def metrics():
    # If prometheus_client is installed and initialized we expose metrics from
    # the dedicated registry. Otherwise return a helpful message with next
    # steps for local development.
    if generate_latest and CollectorRegistry and '_metrics_registry' in globals():
        data = generate_latest(_metrics_registry)
        from fastapi.responses import Response
        return Response(content=data, media_type=CONTENT_TYPE_LATEST)
    from fastapi.responses import PlainTextResponse
    msg = (
        "# prometheus metrics not available\n"
        "To enable Prometheus metrics locally, install the Python package:\n"
        "  pip install prometheus_client\n"
        "Then restart the server and visit /metrics again.\n"
    )
    return PlainTextResponse(msg, status_code=503)

@ttl_cache(ttl=60)
def lever_fetch(company: str) -> List[dict]:
    """Lever public postings fetch with UA header and caching."""
    url = f"https://api.lever.co/v0/postings/{company}?mode=json"
    cb_key = f"cb:lever:{company}"
    try:
        cb_state = getattr(lever_fetch, "_cb", {})
    except Exception:
        cb_state = {}
    fails = cb_state.get(cb_key, 0)
    if fails >= 5:
        raise requests.RequestException("circuit breaker open")

    try:
        r = requests.get(url, timeout=20, headers=UA_HEADERS)
    except requests.RequestException:
        logger.exception("Lever network error for company=%s", company)
        try:
            cb_state[cb_key] = cb_state.get(cb_key, 0) + 1
            lever_fetch._cb = cb_state
        except Exception:
            pass
        raise
    if r.status_code == 404:
        return []
    try:
        r.raise_for_status()
    except requests.HTTPError:
        logger.error("Lever upstream error %s for company=%s", r.status_code, company)
        raise
    try:
        lever_fetch._cb = getattr(lever_fetch, "_cb", {})
        lever_fetch._cb[cb_key] = 0
    except Exception:
        pass
    data = r.json() or []
    out: List[dict] = []
    for job in data:
        out.append({
            "source": "lever",
            "company": company,
            "title": job.get("text", ""),
            "location": job.get("categories", {}).get("location", ""),
            "link": job.get("hostedUrl", "") or job.get("applyUrl", "")
        })
    return out

def text_contains_any(text: str, terms: List[str]) -> bool:
    tx = text.lower()
    return any(t.lower() in tx for t in terms if t)

def filter_items(items: List[dict], q: Optional[str], role: Optional[str], quick: Optional[str]) -> List[dict]:
    if not items:
        return []

    # Role synonyms
    role_terms = ROLE_QUERY_SYNONYMS.get(role or "", [])
    # User query terms
    query_terms = [t.strip() for t in (q or "").split() if t.strip()]
    # Merge
    terms = list(dict.fromkeys([*role_terms, *query_terms]))  # unique order

    filtered = []
    for it in items:
        title = it.get("title","")
        loc = it.get("location","")
        ok = True

        if terms:
            ok = text_contains_any(title, terms) or text_contains_any(loc, terms)

        # quick filters
        if ok and quick:
            if quick == "remote":
                ok = "remote" in title.lower() or "remote" in loc.lower()
            elif quick == "internship":
                ok = "intern" in title.lower()
            elif quick == "entry":
                ok = any(k in title.lower() for k in ["junior","entry","new grad","associate"])

        if ok:
            filtered.append(it)

    # De-dup prefer link, fallback to company+title+location
    seen = set()
    unique = []
    for it in filtered:
        lk = (it.get("link") or "").strip()
        if lk:
            key = ("link", lk)
        else:
            # fallback key
            key = ("fallback", (it.get("company",""), it.get("title",""), it.get("location","")))
        if key not in seen:
            unique.append(it)
            seen.add(key)

    return unique[:100]

# ----------------------------
# Basic endpoints
# ----------------------------
@app.get("/health")
def health():
    return {"status": "ok"}

@app.get("/roles")
def roles():
    return ROLES

# ----------------------------
# Resume keyword matcher
# ----------------------------
@app.post("/keywords/match", response_model=MatchResponse)
def keyword_match(req: MatchRequest):
    role_bank = ROLES.get(req.role)
    if not role_bank:
        raise HTTPException(400, detail="Unknown role")
    jd = req.jd.lower()
    found, missing = [], []
    for kw in role_bank:
        if kw.lower() in jd:
            found.append(kw)
        else:
            missing.append(kw)

    bullets = []
    if missing:
        for m in missing[:6]:
            bullets.append(f"Implemented {m} in a hands-on lab/project to improve team efficiency and user satisfaction.")

    return MatchResponse(found=found, missing=missing, bullets=bullets)

# ----------------------------
# Job Tracker (JSON storage)
# ----------------------------
@app.get("/jobs")
def list_jobs():
    items = read_json(JOBS_FILE, [])
    return {"items": items}

@app.post("/jobs")
def add_job(job: JobItem):
    items = read_json(JOBS_FILE, [])
    job.id = job.id or str(uuid4())
    items.append(job.dict())
    write_json(JOBS_FILE, items)
    return {"ok": True, "id": job.id}

@app.put("/jobs/{job_id}")
def update_job(job_id: str, job: JobItem):
    items = read_json(JOBS_FILE, [])
    found = False
    for i, it in enumerate(items):
        if it.get("id") == job_id:
            new_obj = job.dict()
            new_obj["id"] = job_id
            items[i] = new_obj
            found = True
            break
    if not found:
        raise HTTPException(404, detail="Not found")
    write_json(JOBS_FILE, items)
    return {"ok": True}

@app.delete("/jobs/{job_id}")
def delete_job(job_id: str):
    items = read_json(JOBS_FILE, [])
    items = [it for it in items if it.get("id") != job_id]
    write_json(JOBS_FILE, items)
    return {"ok": True}

# ----------------------------
# Quests & progress (local JSON)
# ----------------------------
QUESTS = {
    "IT Support / Help Desk": [
        "List 5 AD user management tasks for a new hire.",
        "Troubleshoot a VPN can't-connect issue: outline 5 checks.",
        "Create a short runbook for 'Outlook not sending'."
    ],
    "NOC / SOC Tier 1": [
        "Write a 3-step runbook for High CPU alert on web server.",
        "Describe how you'd triage a new SIEM alert.",
        "Outline steps for incident handoff in a ticket."
    ],
    "QA Analyst / Business Analyst": [
        "Draft 5 test cases for login with 2FA.",
        "Write a concise bug report template.",
        "Outline a UAT checklist for a new feature."
    ],
    "Junior Data Analyst": [
        "Load a CSV and create 2 charts to summarize key metrics.",
        "Write a SQL query joining 2 tables on id with filters.",
        "Describe a small ETL pipeline for weekly reporting."
    ],
}

def _read_progress():
    return read_json(PROGRESS_FILE, {
        "streak_days": 0, "quests_completed": 0, "xp": 0, "last_quest_date": None
    })

@app.get("/progress")
def get_progress():
    return _read_progress()

@app.get("/quests/random")
def random_quest(role: str = Query(..., description="One of the seed roles")):
    import random
    bank = QUESTS.get(role) or []
    if not bank:
        raise HTTPException(400, detail="Unknown role")
    return {"role": role, "quest": random.choice(bank)}

@app.post("/quests/complete")
def complete_quest(req: QuestCompleteRequest):
    prog = _read_progress()
    today = date.today().isoformat()
    # Update streak if new day
    if prog.get("last_quest_date") != today:
        # simplistic streak: if last date == yesterday, +1 else reset to 1
        try:
            last = prog.get("last_quest_date")
            if last:
                last_d = datetime.fromisoformat(last).date()
                if (date.today() - last_d).days == 1:
                    prog["streak_days"] = int(prog.get("streak_days",0)) + 1
                else:
                    prog["streak_days"] = 1
            else:
                prog["streak_days"] = 1
        except Exception:
            prog["streak_days"] = 1
    prog["last_quest_date"] = today
    prog["quests_completed"] = int(prog.get("quests_completed",0)) + 1
    prog["xp"] = int(prog.get("xp",0)) + 10
    write_json(PROGRESS_FILE, prog)
    return {"ok": True, "progress": prog}

@app.get("/stats")
def stats():
    prog = _read_progress()
    jobs = read_json(JOBS_FILE, [])
    return {
        "streak_days": prog.get("streak_days",0),
        "quests_completed": prog.get("quests_completed",0),
        "xp": prog.get("xp",0),
        "last_quest_date": prog.get("last_quest_date"),
        "jobs_tracked": len(jobs)
    }

@app.get("/feeds/companies")
def feeds_companies():
    """Return source hints and examples for user convenience."""
    return COMPANY_SOURCE_HINTS

@app.get("/feeds/greenhouse", response_model=FeedResponse)
def feeds_greenhouse(board: str, q: Optional[str]=None, role: Optional[str]=None, quick: Optional[str]=None):
    try:
        items = gh_fetch(board)
    except requests.HTTPError as e:
        # upstream returned non-200
        code = getattr(e.response, "status_code", "error")
        raise HTTPException(status_code=502, detail=f"Greenhouse upstream {code}")
    except requests.RequestException as e:
        raise HTTPException(status_code=502, detail=f"Greenhouse network error: {e}")
    items = filter_items(items, q, role, quick)
    # Normalize items to FeedItem via pydantic
    return FeedResponse(items=[FeedItem(**it) for it in items])

@app.get("/feeds/lever", response_model=FeedResponse)
def feeds_lever(company: str, q: Optional[str]=None, role: Optional[str]=None, quick: Optional[str]=None):
    try:
        items = lever_fetch(company)
    except requests.HTTPError as e:
        code = getattr(e.response, "status_code", "error")
        raise HTTPException(status_code=502, detail=f"Lever upstream {code}")
    except requests.RequestException as e:
        raise HTTPException(status_code=502, detail=f"Lever network error: {e}")
    items = filter_items(items, q, role, quick)
    return FeedResponse(items=[FeedItem(**it) for it in items])

@app.get("/feeds/auto")
def feeds_auto(org: str, q: Optional[str]=None, role: Optional[str]=None, quick: Optional[str]=None):
    org_slug = (org or "").strip().lower()
    items: List[dict] = []

    hint = COMPANY_SOURCE_HINTS.get(org_slug)
    tried = []

    def safe_extend(func, *args):
        try:
            res = func(*args)
            if res:
                items.extend(res)
        except Exception:
            pass

    if hint:
        # Try hinted source first
        if hint["source"] == "greenhouse":
            tried.append(f"gh:{hint['board']}")
            safe_extend(gh_fetch, hint["board"])
        else:
            tried.append(f"lever:{hint['company']}")
            safe_extend(lever_fetch, hint["company"])

    # Try both sources as fallback (in case hint was stale)
    if f"gh:{org_slug}" not in tried:
        safe_extend(gh_fetch, org_slug)
    if f"lever:{org_slug}" not in tried:
        safe_extend(lever_fetch, org_slug)

    filtered = filter_items(items, q, role, quick)
    return {"items": filtered, "hintUsed": hint is not None}
