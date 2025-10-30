from fastapi_mail import FastMail, MessageSchema, ConnectionConfig
from typing import List
import os
from pydantic import EmailStr, BaseModel

class EmailSettings(BaseModel):
    MAIL_USERNAME: str
    MAIL_PASSWORD: str
    MAIL_FROM: str
    MAIL_PORT: int
    MAIL_SERVER: str
    MAIL_TLS: bool
    MAIL_SSL: bool

class EmailNotification(BaseModel):
    email: EmailStr
    subject: str
    body: str

# Configure based on environment variables
email_config = ConnectionConfig(
    MAIL_USERNAME=os.getenv("MAIL_USERNAME", ""),
    MAIL_PASSWORD=os.getenv("MAIL_PASSWORD", ""),
    MAIL_FROM=os.getenv("MAIL_FROM", "notifications@dreamjobstudio.com"),
    MAIL_PORT=int(os.getenv("MAIL_PORT", "587")),
    MAIL_SERVER=os.getenv("MAIL_SERVER", "smtp.gmail.com"),
    MAIL_TLS=True,
    MAIL_SSL=False,
    USE_CREDENTIALS=True
)

async def send_email_notification(to_email: str, subject: str, body: str):
    """Send email notification to user"""
    message = MessageSchema(
        subject=subject,
        recipients=[to_email],
        body=body,
        subtype="html"
    )
    
    fm = FastMail(email_config)
    await fm.send_message(message)

async def send_job_alert(email: str, job_matches: List[dict]):
    """Send job alert email with matching jobs"""
    html_content = """
    <h2>New Job Matches Found!</h2>
    <p>We found these jobs matching your criteria:</p>
    <ul>
    """
    for job in job_matches:
        html_content += f"""
        <li>
            <strong>{job['title']}</strong> at {job['company']}
            <br>Location: {job['location']}
            <br><a href="{job['link']}">View Job</a>
        </li>
        """
    html_content += "</ul>"
    
    await send_email_notification(
        to_email=email,
        subject="New Job Matches - DreamJob Studio",
        body=html_content
    )