# main.py
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from typing import List, Dict, Optional
from uuid import uuid4
import os, json, re
import requests
import httpx
import asyncio
from datetime import date, datetime, timedelta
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

# Rate limiting and caching configurations
RATE_LIMIT_PER_MINUTE = int(os.environ.get("RATE_LIMIT_PER_MIN", "60"))
CACHE_TTL = int(os.environ.get("CACHE_TTL", "3600"))  # 1 hour default
MAX_RETRIES = 3
BACKOFF_FACTOR = 2

# Async HTTP client for better performance
# User-Agent header to mimic a browser
UA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json,text/html",
    "Accept-Language": "en-US,en;q=0.9",
}

async_client = httpx.AsyncClient(
    timeout=30.0,
    limits=httpx.Limits(max_keepalive_connections=20, max_connections=100),
    headers=UA_HEADERS
)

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

# Read roles and keywords
ROLES_FILE = os.path.join(DATA_DIR, "roles_keywords.json")
data = read_json(ROLES_FILE, {})
ROLES = data.get("ROLES", {})
ROLE_QUERY_SYNONYMS = data.get("ROLE_QUERY_SYNONYMS", {})

# Job board platform APIs
PLATFORM_APIS = {
    "linkedin": "https://www.linkedin.com/jobs-guest/jobs/api/seeMoreJobPostings/search",
    "indeed": "https://www.indeed.com/jobs",
    "wellfound": "https://www.wellfound.com/jobs",
    "ycombinator": "https://www.workatastartup.com/jobs",
    "glassdoor": "https://www.glassdoor.com/Job/jobs.htm",
}

# User-Agent header to mimic a browser (some boards require it)
UA_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0 Safari/537.36"
    ),
    "Accept": "application/json,text/html",
    "Accept-Language": "en-US,en;q=0.9",
}

# Known company → source "hints" for /feeds/auto
COMPANY_SOURCE_HINTS = {
    # Greenhouse boards
    "cloudflare": {"source": "greenhouse", "board": "cloudflare"},
    "databricks": {"source": "greenhouse", "board": "databricks"},
    "datadog": {"source": "greenhouse", "board": "datadog"},
    "atlassian": {"source": "greenhouse", "board": "atlassian"},
    "airbnb": {"source": "greenhouse", "board": "airbnb"},
    "doordash": {"source": "greenhouse", "board": "doordash"},
    "coinbase": {"source": "greenhouse", "board": "coinbase"},
    "stripe": {"source": "greenhouse", "board": "stripe"},
    "discord": {"source": "greenhouse", "board": "discord"},
    "notion": {"source": "greenhouse", "board": "notion"},
    "plaid": {"source": "greenhouse", "board": "plaid"},
    "gitlab": {"source": "greenhouse", "board": "gitlab"},
    "square": {"source": "greenhouse", "board": "square"},
    "elastic": {"source": "greenhouse", "board": "elastic"},
    "zapier": {"source": "greenhouse", "board": "zapier"},
    "twilio": {"source": "greenhouse", "board": "twilio"},
    "palantir": {"source": "greenhouse", "board": "palantir"},
    "dropbox": {"source": "greenhouse", "board": "dropbox"},
    "robinhood": {"source": "greenhouse", "board": "robinhood"},
    "instacart": {"source": "greenhouse", "board": "instacart"},
    "affirm": {"source": "greenhouse", "board": "affirm"},
    "asana": {"source": "greenhouse", "board": "asana"},
    "faire": {"source": "greenhouse", "board": "faire"},
    "sourcegraph": {"source": "greenhouse", "board": "sourcegraph"},
    "postman": {"source": "greenhouse", "board": "postman"},
    "scale": {"source": "greenhouse", "board": "scale"},
    "benchling": {"source": "greenhouse", "board": "benchling"},
    "nextdoor": {"source": "greenhouse", "board": "nextdoor"},
    "digitalocean": {"source": "greenhouse", "board": "digitalocean"},
    "segment": {"source": "greenhouse", "board": "segment"},
    # Lever boards
    "figma": {"source": "lever", "board": "figma"},
    "vercel": {"source": "lever", "board": "vercel"},
    "linear": {"source": "lever", "board": "linear"},
    "ramp": {"source": "lever", "board": "ramp"},
    "loom": {"source": "lever", "board": "loom"},
    "reddit": {"source": "lever", "board": "reddit"},
    "airtable": {"source": "lever", "board": "airtable"},
    "samsara": {"source": "lever", "board": "samsara"},
    "confluent": {"source": "lever", "board": "confluent"},
    "retool": {"source": "lever", "board": "retool"},
    "snowflake": {"source": "lever", "board": "snowflake"},
    "netflix": {"source": "lever", "board": "netflix"},
    "rippling": {"source": "lever", "board": "rippling"},
    "clickhouse": {"source": "lever", "board": "clickhouse"},
    "anthropic": {"source": "lever", "board": "anthropic"},
    "temporal": {"source": "lever", "board": "temporal"},
    "replicate": {"source": "lever", "board": "replicate"},
    "replit": {"source": "lever", "board": "replit"},
    "runwayml": {"source": "lever", "board": "runway"},
    "huggingface": {"source": "lever", "board": "huggingface"},
        # More Greenhouse boards
    "auth0": {"source": "greenhouse", "board": "auth0"},
    "carta": {"source": "greenhouse", "board": "carta"},
    "chime": {"source": "greenhouse", "board": "chime"},
    "cockroach": {"source": "greenhouse", "board": "cockroach"},
    "coursera": {"source": "greenhouse", "board": "coursera"},
    "deel": {"source": "greenhouse", "board": "deel"},
    "docker": {"source": "greenhouse", "board": "docker"},
    "fastly": {"source": "greenhouse", "board": "fastly"},
    "flexport": {"source": "greenhouse", "board": "flexport"},
    "gong": {"source": "greenhouse", "board": "gong"},
    "hashicorp": {"source": "greenhouse", "board": "hashicorp"},
    "miro": {"source": "greenhouse", "board": "miro"},
    "mux": {"source": "greenhouse", "board": "mux"},
    "newrelic": {"source": "greenhouse", "board": "newrelic"},
    "niantic": {"source": "greenhouse", "board": "niantic"},
    "notion": {"source": "greenhouse", "board": "notion"},
    "plaid": {"source": "greenhouse", "board": "plaid"},
    "planetscale": {"source": "greenhouse", "board": "planetscale"},
    "quora": {"source": "greenhouse", "board": "quora"},
    "razorpay": {"source": "greenhouse", "board": "razorpay"},
    "redis": {"source": "greenhouse", "board": "redis"},
    "remix": {"source": "greenhouse", "board": "remix"},
    "retool": {"source": "greenhouse", "board": "retool"},
    "roblox": {"source": "greenhouse", "board": "roblox"},
    "samsara": {"source": "greenhouse", "board": "samsara"},
    "scale": {"source": "greenhouse", "board": "scale"},
    "segment": {"source": "greenhouse", "board": "segment"},
    "snyk": {"source": "greenhouse", "board": "snyk"},
    "supabase": {"source": "greenhouse", "board": "supabase"},
    "temporal": {"source": "greenhouse", "board": "temporal"},
    "vercel": {"source": "greenhouse", "board": "vercel"},
    
    # More Lever boards
    "amplitude": {"source": "lever", "board": "amplitude"},
    "asana": {"source": "lever", "board": "asana"},
    "brex": {"source": "lever", "board": "brex"},
    "canva": {"source": "lever", "board": "canva"},
    "databricks": {"source": "lever", "board": "databricks"},
    "discord": {"source": "lever", "board": "discord"},
    "figma": {"source": "lever", "board": "figma"},
    "gitlab": {"source": "lever", "board": "gitlab"},
    "notion": {"source": "lever", "board": "notion"},
    "optimizely": {"source": "lever", "board": "optimizely"},
    "pantheon": {"source": "lever", "board": "pantheon"},
    "quora": {"source": "lever", "board": "quora"},
    "reddit": {"source": "lever", "board": "reddit"},
    "rippling": {"source": "lever", "board": "rippling"},
    "robinhood": {"source": "lever", "board": "robinhood"},
    "sentry": {"source": "lever", "board": "sentry"},
    "shopify": {"source": "lever", "board": "shopify"},
    "slack": {"source": "lever", "board": "slack"},
    "snowflake": {"source": "lever", "board": "snowflake"},
    "stripe": {"source": "lever", "board": "stripe"},
    "twitch": {"source": "lever", "board": "twitch"},
    "uber": {"source": "lever", "board": "uber"},
    "zendesk": {"source": "lever", "board": "zendesk"},
    "zoom": {"source": "lever", "board": "zoom"}
}

# Circuit breaker configuration
CIRCUIT_BREAKER_CONFIG = {
    "max_failures": 5,
    "reset_timeout": 300,  # 5 minutes
    "half_open_timeout": 60  # 1 minute
}

# Metrics tracking
if Counter:
    JOB_FETCH_DURATION = Histogram(
        'job_fetch_duration_seconds',
        'Time spent fetching jobs from sources',
        ['source', 'company'],
        registry=_metrics_registry
    )
    JOB_FETCH_ERRORS = Counter(
        'job_fetch_errors_total',
        'Number of job fetch errors',
        ['source', 'company'],
        registry=_metrics_registry
    )
    JOBS_FOUND = Counter(
        'jobs_found_total',
        'Number of jobs found',
        ['source', 'company'],
        registry=_metrics_registry
    )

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
class Salary(BaseModel):
    min: int
    max: int
    currency: str = "USD"
    
class JobRequirement(BaseModel):
    type: str  # "must_have" or "nice_to_have"
    description: str
    
class JobBenefit(BaseModel):
    category: str  # "health", "pto", "equity", etc.
    description: str
    
class JobItem(BaseModel):
    id: Optional[str] = None
    company: str
    title: str
    location: str
    link: str
    status: str  # Saved/Applied/Interview/Offer/Rejected
    next_action: str
    notes: str
    salary: Optional[Salary] = None
    department: Optional[str] = None
    team: Optional[str] = None
    requirements: List[JobRequirement] = []
    benefits: List[JobBenefit] = []
    application_date: Optional[datetime] = None
    last_status_change: Optional[datetime] = None
    interview_rounds: List[str] = []
    response_time_days: Optional[int] = None
    source: Optional[str] = None
    remote_type: Optional[str] = None  # "remote", "hybrid", "onsite"
    experience_level: Optional[str] = None
    skills_matched: List[str] = []
    skills_missing: List[str] = []
    relevance_score: Optional[float] = None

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
metrics_registry = CollectorRegistry() if CollectorRegistry else None

if Counter and Histogram and metrics_registry:
    REQUEST_COUNT = Counter('dj_requests_total', 'Total HTTP requests', registry=metrics_registry)
    REQUEST_LATENCY = Histogram('dj_request_latency_seconds', 'Request latency', registry=metrics_registry)
    CACHE_HITS = Counter('dj_cache_hits_total', 'Cache hits', registry=metrics_registry)
    CACHE_MISSES = Counter('dj_cache_misses_total', 'Cache misses', registry=metrics_registry)
    UPSTREAM_ERRORS = Counter('dj_upstream_errors_total', 'Upstream fetch errors', registry=metrics_registry)
    JOB_FETCH_DURATION = Histogram(
        'job_fetch_duration_seconds',
        'Time spent fetching jobs from sources',
        ['source', 'company'],
        registry=metrics_registry
    )
    JOB_FETCH_ERRORS = Counter(
        'job_fetch_errors_total',
        'Number of job fetch errors',
        ['source', 'company'],
        registry=metrics_registry
    )
    JOBS_FOUND = Counter(
        'jobs_found_total',
        'Number of jobs found',
        ['source', 'company'],
        registry=metrics_registry
    )


@app.get('/metrics')
def metrics():
    # If prometheus_client is installed and initialized we expose metrics from
    # the dedicated registry. Otherwise return a helpful message with next
    # steps for local development.
    if generate_latest and metrics_registry:
        data = generate_latest(metrics_registry)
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

    # Role synonyms and role-specific keywords
    role_terms = ROLE_QUERY_SYNONYMS.get(role or "", [])
    role_keywords = []
    role_category = ""
    for category, roles in ROLES.items():
        if role in roles:
            role_keywords = roles[role]
            role_category = category
            break
    
    # User query terms
    query_terms = [t.strip() for t in (q or "").split() if t.strip()]
    
    # Experience level terms
    entry_terms = ["entry level", "junior", "associate", "new grad", "early career", "entry-level"]
    mid_terms = ["mid level", "intermediate", "mid-senior", "mid-career"]
    senior_terms = ["senior", "staff", "principal", "lead", "architect"]
    
    # Technology stack terms
    tech_stack = {
        "frontend": ["react", "vue", "angular", "javascript", "typescript", "html", "css"],
        "backend": ["python", "java", "node", "go", "ruby", "php", "c#", "scala"],
        "cloud": ["aws", "azure", "gcp", "kubernetes", "docker"],
        "data": ["sql", "python", "r", "hadoop", "spark", "tableau", "power bi"],
        "ml": ["tensorflow", "pytorch", "scikit-learn", "machine learning", "deep learning"]
    }
    
    # Merge all terms
    terms = list(dict.fromkeys([*role_terms, *query_terms, role or ""]))  # unique order

    filtered = []
    for it in items:
        title = it.get("title", "").lower()
        loc = it.get("location", "").lower()
        description = it.get("description", "").lower() if it.get("description") else ""
        department = it.get("department", "").lower()
        
        # Initialize scoring
        score = 0
        max_score = 10
        
        # Basic role matching (higher weight)
        if terms:
            title_match = any(term.lower() in title for term in terms)
            desc_match = description and any(term.lower() in description for term in terms)
            dept_match = department and any(term.lower() in department for term in terms)
            
            if title_match:
                score += 5
            if desc_match:
                score += 3
            if dept_match:
                score += 2

        # Role-specific keyword matching
        if role_keywords:
            keyword_matches = sum(1 for kw in role_keywords 
                                if kw.lower() in title or kw.lower() in description)
            score += min(3, keyword_matches)  # Cap at 3 points
            
        # Tech stack matching based on role category
        if role_category:
            relevant_tech = []
            if role_category == "Software Engineering":
                relevant_tech = tech_stack["frontend"] + tech_stack["backend"] + tech_stack["cloud"]
            elif role_category == "Data Science":
                relevant_tech = tech_stack["data"] + tech_stack["ml"]
                
            tech_matches = sum(1 for tech in relevant_tech 
                             if tech in title or tech in description)
            score += min(2, tech_matches)  # Cap at 2 points
            
        # Experience level matching
        if quick:
            if quick == "remote" and ("remote" in title.lower() or "remote" in loc.lower()):
                score += 2
            elif quick == "entry" and any(term in title.lower() for term in entry_terms):
                score += 2
            elif quick == "mid" and any(term in title.lower() for term in mid_terms):
                score += 2
            elif quick == "senior" and any(term in title.lower() for term in senior_terms):
                score += 2
                
        # Add high-quality indicators
        if "excellent" in description or "required" in description:
            score += 1
        if all(skill.lower() in description for skill in role_keywords[:3]):  # Core skills match
            score += 2
            
        # Add to filtered list if meets minimum score threshold
        if score >= 5:  # Minimum matching threshold
            item = dict(it)
            item["relevance_score"] = score
            item["posted"] = item.get("posted") or datetime.now().isoformat()
            filtered.append(item)

    # De-duplicate and sort by relevance and date
    seen = set()
    unique = []
    for it in filtered:
        lk = (it.get("link") or "").strip()
        if lk:
            key = ("link", lk)
        else:
            key = ("fallback", (it.get("company",""), it.get("title",""), it.get("location","")))
        if key not in seen:
            # Enhance item with additional metadata
            it["matched_keywords"] = [kw for kw in role_keywords 
                                    if kw.lower() in it.get("title", "").lower() 
                                    or kw.lower() in it.get("description", "").lower()]
            it["experience_level"] = next(
                (level for level, terms in {
                    "Entry Level": entry_terms,
                    "Mid Level": mid_terms,
                    "Senior Level": senior_terms
                }.items() if any(term in it.get("title", "").lower() for term in terms)),
                "Not Specified"
            )
            unique.append(it)
            seen.add(key)
    
    # Sort by relevance score (primary) and post date (secondary)
    sorted_items = sorted(
        unique,
        key=lambda x: (
            x.get("relevance_score", 0),
            datetime.fromisoformat(x.get("posted", "2000-01-01"))
        ),
        reverse=True
    )
    
    return sorted_items[:100]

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
# Job Analytics Models
# ----------------------------
class JobAnalytics(BaseModel):
    total_jobs: int
    jobs_by_status: Dict[str, int]
    jobs_by_company: Dict[str, int]
    response_rates: Dict[str, float]
    avg_response_time: float
    skills_frequency: Dict[str, int]
    salary_ranges: Dict[str, List[int]]
    remote_distribution: Dict[str, int]
    application_timeline: List[Dict[str, any]]

# ----------------------------
# Job Tracker (JSON storage)
# ----------------------------
@app.get("/jobs")
def list_jobs(
    status: Optional[str] = None,
    company: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None
):
    items = read_json(JOBS_FILE, [])
    
    # Apply filters
    if status:
        items = [job for job in items if job.get("status") == status]
    if company:
        items = [job for job in items if job.get("company").lower() == company.lower()]
    if date_from:
        from_date = datetime.fromisoformat(date_from)
        items = [job for job in items if job.get("application_date") 
                and datetime.fromisoformat(job["application_date"]) >= from_date]
    if date_to:
        to_date = datetime.fromisoformat(date_to)
        items = [job for job in items if job.get("application_date") 
                and datetime.fromisoformat(job["application_date"]) <= to_date]
    
    return {"items": items}

@app.post("/jobs")
def add_job(job: JobItem):
    items = read_json(JOBS_FILE, [])
    job.id = job.id or str(uuid4())
    job.application_date = job.application_date or datetime.now()
    job.last_status_change = datetime.now()
    
    # Calculate skills match if we have role data
    if job.title:
        role_keywords = []
        for category, roles in ROLES.items():
            for role_name, skills in roles.items():
                if role_name.lower() in job.title.lower():
                    role_keywords = skills
                    break
            if role_keywords:
                break
        
        if role_keywords:
            description = f"{job.title} {job.notes}".lower()
            job.skills_matched = [skill for skill in role_keywords 
                                if skill.lower() in description]
            job.skills_missing = [skill for skill in role_keywords 
                                if skill.lower() not in description]
    
    items.append(job.dict())
    write_json(JOBS_FILE, items)
    return {"ok": True, "id": job.id}

@app.get("/jobs/analytics")
def get_job_analytics(date_from: Optional[str] = None, date_to: Optional[str] = None):
    items = read_json(JOBS_FILE, [])
    
    # Filter by date range if provided
    if date_from:
        from_date = datetime.fromisoformat(date_from)
        items = [job for job in items if job.get("application_date") 
                and datetime.fromisoformat(job["application_date"]) >= from_date]
    if date_to:
        to_date = datetime.fromisoformat(date_to)
        items = [job for job in items if job.get("application_date") 
                and datetime.fromisoformat(job["application_date"]) <= to_date]
    
    # Calculate analytics
    analytics = JobAnalytics(
        total_jobs=len(items),
        jobs_by_status={},
        jobs_by_company={},
        response_rates={},
        avg_response_time=0,
        skills_frequency={},
        salary_ranges={},
        remote_distribution={},
        application_timeline=[]
    )
    
    # Populate analytics
    for job in items:
        # Status distribution
        status = job.get("status", "Unknown")
        analytics.jobs_by_status[status] = analytics.jobs_by_status.get(status, 0) + 1
        
        # Company distribution
        company = job.get("company", "Unknown")
        analytics.jobs_by_company[company] = analytics.jobs_by_company.get(company, 0) + 1
        
        # Skills frequency
        for skill in job.get("skills_matched", []):
            analytics.skills_frequency[skill] = analytics.skills_frequency.get(skill, 0) + 1
        
        # Salary ranges
        if job.get("salary"):
            range_key = f"{job['salary']['min']//10000}0k-{job['salary']['max']//10000}0k"
            if range_key not in analytics.salary_ranges:
                analytics.salary_ranges[range_key] = []
            analytics.salary_ranges[range_key].append(job["salary"]["max"])
        
        # Remote work distribution
        remote_type = job.get("remote_type", "Unknown")
        analytics.remote_distribution[remote_type] = analytics.remote_distribution.get(remote_type, 0) + 1
        
        # Application timeline
        if job.get("application_date"):
            analytics.application_timeline.append({
                "date": job["application_date"],
                "status": job.get("status"),
                "company": job.get("company")
            })
    
    # Calculate response rates and times
    responded = [job for job in items if job.get("status") != "Applied"]
    if items:
        analytics.response_rates = {
            "overall": len(responded) / len(items),
            "by_company": {}
        }
        
        response_times = []
        for job in responded:
            if job.get("application_date") and job.get("last_status_change"):
                app_date = datetime.fromisoformat(job["application_date"])
                status_date = datetime.fromisoformat(job["last_status_change"])
                response_time = (status_date - app_date).days
                response_times.append(response_time)
                
        if response_times:
            analytics.avg_response_time = sum(response_times) / len(response_times)
    
    return analytics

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

@app.get("/jobs/{job_id}/similar")
def get_similar_jobs(job_id: str, limit: int = 5):
    """Find similar jobs based on title, skills, and requirements"""
    items = read_json(JOBS_FILE, [])
    
    # Find the target job
    target_job = next((job for job in items if job.get("id") == job_id), None)
    if not target_job:
        raise HTTPException(404, detail="Job not found")
    
    # Create a feature vector for the target job
    target_features = set()
    
    # Add normalized title words
    title_words = set(target_job["title"].lower().split())
    target_features.update(title_words)
    
    # Add skills
    target_features.update(target_job.get("skills_matched", []))
    
    # Add requirements
    for req in target_job.get("requirements", []):
        req_words = set(req["description"].lower().split())
        target_features.update(req_words)
    
    # Calculate similarity scores for all other jobs
    similarity_scores = []
    for job in items:
        if job["id"] == job_id:
            continue
            
        # Create feature vector for comparison job
        job_features = set()
        job_features.update(job["title"].lower().split())
        job_features.update(job.get("skills_matched", []))
        for req in job.get("requirements", []):
            job_features.update(req["description"].lower().split())
        
        # Calculate Jaccard similarity
        similarity = len(target_features.intersection(job_features)) / len(target_features.union(job_features))
        
        # Boost score for same company
        if job["company"] == target_job["company"]:
            similarity *= 1.2
        
        # Boost score for similar salary range if available
        if target_job.get("salary") and job.get("salary"):
            target_avg = (target_job["salary"]["min"] + target_job["salary"]["max"]) / 2
            job_avg = (job["salary"]["min"] + job["salary"]["max"]) / 2
            if abs(target_avg - job_avg) / target_avg < 0.2:  # Within 20%
                similarity *= 1.1
        
        similarity_scores.append((similarity, job))
    
    # Sort by similarity and return top matches
    similar_jobs = sorted(similarity_scores, key=lambda x: x[0], reverse=True)
    return {
        "items": [job for score, job in similar_jobs[:limit]],
        "source_job": target_job
    }

@app.get("/jobs/recommendations")
def get_job_recommendations(limit: int = 10):
    """Get personalized job recommendations based on application history"""
    items = read_json(JOBS_FILE, [])
    
    if not items:
        return {"items": [], "reason": "No application history available"}
    
    # Analyze user's application patterns
    applied_jobs = [job for job in items if job["status"] != "Rejected"]
    if not applied_jobs:
        return {"items": [], "reason": "No successful applications to base recommendations on"}
    
    # Extract key preferences
    preferred_companies = Counter(job["company"] for job in applied_jobs)
    preferred_titles = Counter(job["title"] for job in applied_jobs)
    preferred_skills = Counter()
    for job in applied_jobs:
        preferred_skills.update(job.get("skills_matched", []))
    
    # Get active job listings
    active_items = []
    async def fetch_recommendations():
        nonlocal active_items
        # Use most common job title as search query
        most_common_title = preferred_titles.most_common(1)[0][0]
        for hint in COMPANY_SOURCE_HINTS.values():
            try:
                if hint["source"] == "greenhouse":
                    items = await fetch_jobs_batch([hint["board"]], "greenhouse", most_common_title)
                else:
                    items = await fetch_jobs_batch([hint["board"]], "lever", most_common_title)
                active_items.extend(items)
            except Exception as e:
                logger.error(f"Error fetching recommendations: {str(e)}")
    
    asyncio.run(fetch_recommendations())
    
    # Score jobs based on user preferences
    scored_jobs = []
    for job in active_items:
        score = 0
        
        # Company preference
        company_freq = preferred_companies.get(job["company"], 0)
        score += (company_freq / len(applied_jobs)) * 3
        
        # Title similarity
        title = job["title"].lower()
        for preferred_title, freq in preferred_titles.most_common():
            if preferred_title.lower() in title or title in preferred_title.lower():
                score += (freq / len(applied_jobs)) * 2
        
        # Skills match
        job_skills = set()
        description = job.get("description", "").lower()
        for skill, freq in preferred_skills.most_common():
            if skill.lower() in description:
                score += (freq / sum(preferred_skills.values()))
        
        if score > 0:
            scored_jobs.append((score, job))
    
    # Sort by score and return top recommendations
    recommendations = sorted(scored_jobs, key=lambda x: x[0], reverse=True)
    return {
        "items": [job for score, job in recommendations[:limit]],
        "preferences": {
            "top_companies": dict(preferred_companies.most_common(3)),
            "top_titles": dict(preferred_titles.most_common(3)),
            "top_skills": dict(preferred_skills.most_common(5))
        }
    }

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

def fetch_jobs_from_api(role: str, source: str) -> List[dict]:
    """Fetch jobs from company career pages and job boards."""
    try:
        items = []
        headers = {**UA_HEADERS, "Accept": "application/json"}
        
        if source == "greenhouse":
            # Fetch from Greenhouse API
            for company, hint in COMPANY_SOURCE_HINTS.items():
                if hint["source"] == "greenhouse":
                    try:
                        jobs = gh_fetch(hint["board"])
                        filtered = [
                            job for job in jobs
                            if role.lower() in job.get("title", "").lower()
                        ]
                        items.extend(filtered)
                    except Exception as e:
                        logger.error(f"Error fetching from Greenhouse {company}: {str(e)}")
        
        elif source == "lever":
            # Fetch from Lever API
            for company, hint in COMPANY_SOURCE_HINTS.items():
                if hint["source"] == "lever":
                    try:
                        jobs = lever_fetch(company)
                        filtered = [
                            job for job in jobs
                            if role.lower() in job.get("title", "").lower()
                        ]
                        items.extend(filtered)
                    except Exception as e:
                        logger.error(f"Error fetching from Lever {company}: {str(e)}")
        
        return items
    except Exception as e:
        logger.error(f"Error fetching from {source}: {str(e)}")
        return []

async def fetch_with_timeout(url: str, timeout: int = 30) -> dict:
    """Fetch URL with timeout and retries"""
    for attempt in range(MAX_RETRIES):
        try:
            async with async_client.stream('GET', url, timeout=timeout) as response:
                response.raise_for_status()
                return await response.json()
        except (httpx.TimeoutException, httpx.HTTPError) as e:
            if attempt == MAX_RETRIES - 1:
                raise
            await asyncio.sleep(BACKOFF_FACTOR ** attempt)

async def fetch_jobs_batch(companies: List[str], source: str, role: str) -> List[dict]:
    """Fetch jobs from multiple companies in parallel"""
    tasks = []
    for company in companies:
        if source == "greenhouse":
            url = f"https://boards.greenhouse.io/{company}/jobs?format=json"
        else:  # lever
            url = f"https://api.lever.co/v0/postings/{company}?mode=json"
        tasks.append(fetch_with_timeout(url))
    
    results = await asyncio.gather(*tasks, return_exceptions=True)
    
    jobs = []
    for company, result in zip(companies, results):
        if isinstance(result, Exception):
            logger.error(f"Error fetching from {company}: {str(result)}")
            continue
            
        try:
            if source == "greenhouse":
                items = result.get("jobs", [])
                jobs.extend([{
                    "source": "greenhouse",
                    "company": company,
                    "title": job.get("title", ""),
                    "location": (job.get("location") or {}).get("name", ""),
                    "link": job.get("absolute_url", ""),
                    "department": job.get("department", ""),
                    "description": job.get("description", ""),
                    "requirements": job.get("requirements", ""),
                    "posted": job.get("updated_at", "")
                } for job in items])
            else:
                items = result if isinstance(result, list) else []
                jobs.extend([{
                    "source": "lever",
                    "company": company,
                    "title": job.get("text", ""),
                    "location": job.get("categories", {}).get("location", ""),
                    "link": job.get("hostedUrl", "") or job.get("applyUrl", ""),
                    "department": job.get("categories", {}).get("department", ""),
                    "description": job.get("description", ""),
                    "requirements": job.get("lists", {}).get("requirements", []),
                    "posted": job.get("createdAt", "")
                } for job in items])
        except Exception as e:
            logger.error(f"Error processing {company} data: {str(e)}")
            continue
            
    return jobs

@app.get("/feeds/auto")
async def feeds_auto(
    org: str = "", 
    q: Optional[str]=None, 
    role: Optional[str]=None, 
    quick: Optional[str]=None,
    salary_min: Optional[int]=None,
    salary_max: Optional[int]=None,
    remote_only: Optional[bool]=False,
    experience_level: Optional[str]=None
):
    """
    Enhanced job feed endpoint with:
    - Async parallel fetching
    - Salary filtering
    - Remote work filtering
    - Experience level filtering
    - Improved error handling
    """
    if not role:
        return {"items": [], "error": "Role is required"}
        
    items: List[dict] = []
    
    try:
        greenhouse_companies = []
        lever_companies = []
        
        # Organize companies by source
        if not org or org == "All Platforms":
            for company, hint in COMPANY_SOURCE_HINTS.items():
                if hint["source"] == "greenhouse":
                    greenhouse_companies.append(hint["board"])
                else:
                    lever_companies.append(company)
        else:
            org_slug = org.strip().lower()
            hint = COMPANY_SOURCE_HINTS.get(org_slug)
            if hint:
                if hint["source"] == "greenhouse":
                    greenhouse_companies = [hint["board"]]
                else:
                    lever_companies = [org_slug]
            else:
                # Try both sources as fallback
                greenhouse_companies = [org_slug]
                lever_companies = [org_slug]
        
        # Fetch jobs in parallel
        async with asyncio.TaskGroup() as tg:
            gh_task = None
            lever_task = None
            
            if greenhouse_companies:
                gh_task = tg.create_task(fetch_jobs_batch(greenhouse_companies, "greenhouse", role))
            if lever_companies:
                lever_task = tg.create_task(fetch_jobs_batch(lever_companies, "lever", role))
            
        # Collect results
        if gh_task:
            items.extend(gh_task.result())
        if lever_task:
            items.extend(lever_task.result())
            
        # Extract salary information
        for item in items:
            if not item.get("salary_range"):
                desc = item.get("description", "").lower()
                # Simple salary extraction - could be improved with ML/regex
                salary_matches = re.findall(r'\$(\d{2,3})[k,-]\s*(\d{2,3})k', desc)
                if salary_matches:
                    min_sal, max_sal = salary_matches[0]
                    item["salary_range"] = {
                        "min": int(min_sal) * 1000,
                        "max": int(max_sal) * 1000
                    }
                    
        # Apply filters
        if salary_min:
            items = [it for it in items 
                    if it.get("salary_range") and it["salary_range"]["max"] >= salary_min]
        if salary_max:
            items = [it for it in items 
                    if it.get("salary_range") and it["salary_range"]["min"] <= salary_max]
        if remote_only:
            items = [it for it in items 
                    if "remote" in it.get("location", "").lower() 
                    or "remote" in it.get("title", "").lower()
                    or "remote" in it.get("description", "").lower()]
        if experience_level:
            level_keywords = {
                "entry": ["entry", "junior", "associate", "new grad"],
                "mid": ["mid", "intermediate", "mid-level"],
                "senior": ["senior", "lead", "principal", "staff"]
            }.get(experience_level.lower(), [])

        # Apply filters and ensure recent jobs
        filtered = filter_items(items, q, role, quick)
        
        # Filter for last 7 days and add dates for sorting
        seven_days_ago = datetime.now() - timedelta(days=7)
        recent_items = []
        
        for item in filtered:
            try:
                # Add post date if missing
                if not item.get("posted"):
                    item["posted"] = datetime.now().isoformat()
                
                # Parse date and filter
                post_date = datetime.fromisoformat(item["posted"].split("T")[0])
                if post_date >= seven_days_ago:
                    recent_items.append(item)
            except (ValueError, AttributeError):
                # Skip items with invalid dates
                continue
        
        # Sort by date (newest first)
        recent_items.sort(
            key=lambda x: datetime.fromisoformat(x.get("posted", "2000-01-01").split("T")[0]),
            reverse=True
        )
        
        if not recent_items:
            return {
                "items": [],
                "message": "No recent jobs found. Try adjusting your search criteria or checking more companies."
            }
            
        return {"items": recent_items}
        
    except Exception as e:
        logger.error(f"Error in feeds_auto: {str(e)}")
        return {"items": [], "error": "Failed to fetch jobs. Please try again."}

if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8080)