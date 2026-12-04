# ==============================================================================
# This file contains services that interact with external APIs.
# It now sends emails via Gmail SMTP only.
# va_whack.api\app\services\email_service.py
# ==============================================================================

import base64
import datetime
import smtplib
import traceback
from email.mime.text import MIMEText
from google.auth.transport.requests import Request
from google_auth_httplib2 import AuthorizedHttp
import httplib2
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from app.core.security import settings

from typing import Optional, List

from app.models.models import EngagementGame, VAScaleGame
from ..core.config import settings

SCOPES = ["https://www.googleapis.com/auth/gmail.send"]
# Each send owns its transport; httplib2 clients are not thread-safe.
MAIL_TIMEOUT_SECONDS = 10


class BoundedRefreshRequest(Request):
    def __call__(self, *args, **kwargs):
        kwargs["timeout"] = MAIL_TIMEOUT_SECONDS
        return super().__call__(*args, **kwargs)


def get_gmail_service():
    """Bound refresh and Gmail transport calls, without automatic auth retries."""
    creds = Credentials(
        None, refresh_token=settings.GMAIL_API_REFRESH_TOKEN,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=settings.GMAIL_API_CLIENT_ID,
        client_secret=settings.GMAIL_API_CLIENT_SECRET, scopes=SCOPES,
    )
    creds.refresh(BoundedRefreshRequest())
    http = AuthorizedHttp(creds, http=httplib2.Http(timeout=MAIL_TIMEOUT_SECONDS), max_refresh_attempts=0)
    return build("gmail", "v1", http=http, cache_discovery=False, static_discovery=True)


def send_via_gmail_api(to_email: str, subject: str, html_content: str) -> bool:
    """Send email via Gmail API (preferred)."""
    try:
        service = get_gmail_service()
        message = MIMEText(html_content, "html")
        message["to"] = to_email
        message["subject"] = subject
        message["from"] = settings.GMAIL_API_USER

        raw_message = base64.urlsafe_b64encode(message.as_bytes()).decode()
        send_result = (
            service.users()
            .messages()
            .send(userId="me", body={"raw": raw_message})
            .execute(num_retries=0)
        )
        print(f"✅ Message sent successfully: {send_result['id']}")
        return True
    except Exception as e:
        print(f"❌ Gmail API failed: {e}")
        traceback.print_exc()
        return False
    
def _send_via_gmail_smtp(to_email: str, subject: str, html_content: str) -> bool:
    """
    Send email using Gmail's free SMTP servers.
    Requires:
      - settings.GMAIL_SMTP_USER = your Gmail address
      - settings.GMAIL_SMTP_APP_PASSWORD = 16-char app password
    """
    try:
        msg = MIMEText(html_content, "html")
        msg["Subject"] = subject
        msg["From"] = settings.GMAIL_SMTP_USER
        msg["To"] = to_email

        with smtplib.SMTP(settings.SMTP_SERVER, settings.SMTP_PORT, timeout=MAIL_TIMEOUT_SECONDS) as server:
            server.starttls()
            server.login(settings.GMAIL_SMTP_USER, settings.GMAIL_SMTP_APP_PASSWORD)
            server.sendmail(settings.GMAIL_SMTP_USER, [to_email], msg.as_string())
        return True
    except Exception as e:
        print(f"Gmail SMTP failed: {e}")
        return False


def send_email(to_email: str, subject: str, html_content: str, player_name: Optional[str] = "User") -> bool:
    """Main send function – always uses Gmail API now."""
    return send_via_gmail_api(to_email, subject, html_content)


def build_common_email_template(player_name: str, content_html: str) -> str:
    return f"""
<!DOCTYPE html>
<html>
<head>
  <meta charset="UTF-8">
  <style>
    body {{
      font-family: Arial, sans-serif;
      background-color: #f4f7fa;
      color: #333;
      margin: 0;
      padding: 0;
    }}
    .container {{
      max-width: 600px;
      margin: 40px auto;
      background-color: #ffffff;
      border-radius: 8px;
      overflow: hidden;
      box-shadow: 0 2px 8px rgba(0,0,0,0.1);
    }}
    .header {{
      background-color: #1d4ed8;
      color: white;
      padding: 20px;
      text-align: center;
    }}
    .header h1 {{
      margin: 0;
      font-size: 24px;
    }}
    .content {{
      padding: 25px;
    }}
    .footer {{
      background-color: #f0f0f0;
      padding: 15px;
      font-size: 12px;
      text-align: center;
      color: #666;
    }}
    h3 {{
      color: #1d4ed8;
    }}
    ul {{
      padding-left: 20px;
    }}
    ul li {{
      margin-bottom: 4px;
    }}
    .summary-box {{
      background-color: #f9f9f9;
      border: 1px solid #ddd;
      padding: 15px;
      border-radius: 5px;
      margin-top: 10px;
    }}
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>👁️ Vision Testing App</h1>
    </div>
    <div class="content">
      <p>Hello <strong>{player_name}</strong>,</p>
      <p>Here is your personalized summary from your recent vision test session:</p>

      {content_html}

      <p style="margin-top: 20px;">👓 Stay sharp and take care of your eyes!</p>
    </div>
    <div class="footer">
      &copy; {datetime.datetime.now().year} Vision Testing App. All rights reserved.<br>
      This is an automated message. Please do not reply.
    </div>
  </div>
</body>
</html>
"""


def send_password_reset(recipient_email: str, code: str, reference: str):
    html = (
        "<h3>Reset your Vision Testing App password</h3>"
        f"<p>Recovery request: <strong>{reference}</strong>. Use the form showing this reference.</p>"
        "<p>Copy this code into that form:</p>"
        f"<h2>{code}</h2>"
        "<p>This code expires in 15 minutes. If you previously used email PIN login, "
        "you can choose a username and password for your existing account.</p>"
        "<p>If you did not request this, ignore this email. Your password has not changed.</p>"
    )
    return send_email(recipient_email, "Reset your Vision Testing App password", html)


def send_report_email_confirmation(recipient_email: str, code: str):
    html = (
        "<h3>Confirm your report email</h3>"
        "<p>Enter this code in your profile to enable emailed vision reports:</p>"
        f"<h2>{code}</h2>"
        "<p>This code expires in 15 minutes. It is not a login code.</p>"
        "<p>If you did not request this, ignore this message.</p>"
    )
    return send_email(recipient_email, "Confirm your vision report email", html)


# Sends a verification PIN email
def send_verification_pin(user_name: str, recipient_email: str, pin: str):
    pin_html = f"""
        <h3>🔐 Verification Code</h3>
        <p>Thank you for registering for the Vision Testing App.</p>
        <p>Your verification PIN is:</p>
        <h2><strong>{pin}</strong></h2>
        <p>This PIN will expire in <strong>{settings.PIN_EXPIRATION_MINUTES} minutes</strong>.</p>
        <p>If you did not request this, please ignore this email.</p>
    """
    html_content = build_common_email_template(user_name, pin_html)
    return send_email(recipient_email, "Vision Testing App Verification Code", html_content)


# Sends the AI-generated summary report to the player
def send_summary_report(
    recipient_email: str,
    player_name: str,
    report: str,
    scale_game: VAScaleGame,
    engagement_games: List[EngagementGame]
):
    formatted_report = report.replace('\n', '<br>')

    # Extract scale game score
    scale_score = scale_game.score if scale_game and scale_game.score else None
    scale_game_html = f"""
        <h3>🔍 Visual Acuity Scale Game</h3>
        <ul>
            <li><strong>Final logMAR:</strong> {scale_score.final_va if scale_score else 'N/A'}</li>
            <li><strong>Best logMAR:</strong> {scale_score.best_va if scale_score else 'N/A'}</li>
            <li><strong>Scale Steps Taken:</strong> {scale_score.n if scale_score else 'N/A'}</li>
        </ul>
    """

    # Add all 5 Engagement Game levels
    difficulty_levels = ["Very Easy", "Easy", "Medium", "Hard", "Very Hard"]
    engagement_blocks = []
    for i, game in enumerate(engagement_games[:5]):
        score = game.score
        level = difficulty_levels[i] if i < len(difficulty_levels) else f"Level {i+1}"
        if not score:
            continue
        engagement_blocks.append(f"""
            <h4>{level}</h4>
            <ul>
                <li>Detection Speed (SS₁): {score.detection_speed}</li>
                <li>Detection Accuracy (SS₂): {score.detection_accuracy}</li>
                <li>Spatial Uniformity (SS₃): {score.spatial_uniformity}</li>
                <li>Sensitivity Threshold (SS₄): {score.sensitivity_threshold}</li>
                <li>False Positive Rate (SS₅): {score.false_positive_rate}</li>
                <li>Miss Rate (SS₆): {score.miss_rate}</li>
                <li>Click Validity (SS₇): {score.click_validity}</li>
                <li>Trial Consistency (SS₈): {score.trial_consistency}</li>
                <li>Max Hit Streak (SS₉): {score.max_hit_streak}</li>
                <li>Coordination Proxy (SS₁₀): {score.coordination_proxy}</li>
                <li>Target Discrimination (SS₁₁): {score.target_discrimination}</li>
                <li>VA Final (logMAR): {score.va_final}</li>
            </ul>
        """)

    engagement_html = f"""
        <h3>🎯 Engagement Game Results</h3>
        {''.join(engagement_blocks)}
    """

    combined_content = f"""
        {scale_game_html}
        {engagement_html}
        <h3>📝 AI Summary</h3>
        <div class="summary-box">{formatted_report}</div>
    """

    html_content = build_common_email_template(player_name, combined_content)
    return send_email(recipient_email, "Your Vision Test Report and Summary", html_content, player_name)
