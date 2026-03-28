"""
Email notification service using SMTP
"""
import os
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from dotenv import load_dotenv

load_dotenv()

EMAIL_SENDER = os.getenv("EMAIL_SENDER")
EMAIL_PASSWORD = os.getenv("EMAIL_PASSWORD")
EMAIL_RECIPIENT = os.getenv("EMAIL_RECIPIENT")


APP_HOST = os.getenv("APP_HOST", "http://localhost:5000")


def send_email(subject: str, body: str, recipient: str = None, book_id: str = None, action_type: str = None, chapter_id: str = None):
    """
    Send an email notification.
    Uses Gmail SMTP with App Password.
    """
    to_email = recipient or EMAIL_RECIPIENT

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = EMAIL_SENDER
    msg["To"] = to_email

    # Action Button Logic
    action_html = ""
    if action_type == "outline" and book_id:
        approve_url = f"{APP_HOST}/review-outline/{book_id}"
        action_html = f"""
        <div style="margin-top: 30px; text-align: center;">
            <a href="{approve_url}" style="background-color: #e94560; color: white; padding: 14px 25px; text-decoration: none; border-radius: 5px; font-weight: bold; display: inline-block;">
                🔍 REVIEW & APPROVE OUTLINE
            </a>
            <p style="color: #666; font-size: 12px; margin-top: 10px;">Click here to read the outline and authorize the next stage.</p>
        </div>
        """
    elif action_type == "chapter" and chapter_id:
        approve_url = f"{APP_HOST}/review-chapter/{chapter_id}"
        action_html = f"""
        <div style="margin-top: 30px; text-align: center;">
            <a href="{approve_url}" style="background-color: #0f3460; color: white; padding: 14px 25px; text-decoration: none; border-radius: 5px; font-weight: bold; display: inline-block;">
                📑 REVIEW & APPROVE CHAPTER
            </a>
            <p style="color: #666; font-size: 12px; margin-top: 10px;">Click to read this chapter and authorize it for the final book.</p>
        </div>
        """

    elif action_type == "final" and book_id:
        download_url = f"{APP_HOST}/approve-final/{book_id}?mode=download"
        n8n_url = f"{APP_HOST}/approve-final/{book_id}?mode=n8n"
        action_html = f"""
        <div style="margin-top: 30px; text-align: center;">
            <div style="margin-bottom: 20px;">
                <a href="{download_url}" style="background-color: #e94560; color: white; padding: 14px 25px; text-decoration: none; border-radius: 5px; font-weight: bold; display: inline-block; width: 200px;">
                    🚀 AUTO-DOWNLOAD
                </a>
                <p style="color: #666; font-size: 11px; margin-top: 5px;">Compile and download immediately.</p>
            </div>
            <div>
                <a href="{n8n_url}" style="background-color: #16213e; color: white; padding: 14px 25px; text-decoration: none; border-radius: 5px; font-weight: bold; display: inline-block; width: 200px;">
                    ⚙️ AUTHORIZE N8N
                </a>
                <p style="color: #666; font-size: 11px; margin-top: 5px;">Update status and run manually in n8n.</p>
            </div>
        </div>
        """

    # Plain text version
    text_part = MIMEText(body, "plain")
    
    # HTML version
    html_body = f"""
    <html>
    <body style="font-family: Arial, sans-serif; max-width: 600px; margin: 0 auto; padding: 20px; background: #f4f4f4;">
        <div style="background: linear-gradient(135deg, #1a1a2e, #16213e); padding: 30px; border-radius: 10px 10px 0 0; text-align: center;">
            <h1 style="color: #e94560; margin: 0; font-size: 24px;">📚 Book Generation System</h1>
        </div>
        <div style="background: white; padding: 30px; border-radius: 0 0 10px 10px; border: 1px solid #ddd; border-top: none;">
            <p style="white-space: pre-line; color: #333; line-height: 1.6; font-size: 16px;">{body}</p>
            {action_html}
        </div>
        <hr style="border: none; border-top: 1px solid #eee; margin: 30px 0;">
        <p style="color: #999; font-size: 11px; text-align: center;">Automated Book Generation — Human-in-the-Loop AI</p>
    </body>
    </html>
    """
    html_part = MIMEText(html_body, "html")

    msg.attach(text_part)
    msg.attach(html_part)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login(EMAIL_SENDER, EMAIL_PASSWORD)
            server.sendmail(EMAIL_SENDER, to_email, msg.as_string())
        print(f"✅ Email sent: {subject}")
        return True
    except Exception as e:
        print(f"❌ Email failed: {e}")
        return False


# Pre-defined notification templates

def notify_outline_ready(book_title: str, book_id: str):
    send_email(
        subject=f"📋 Outline Ready for Review — {book_title}",
        book_id=book_id,
        action_type="outline",
        body=f"""Hello Editor,

The outline for your book has been generated and is ready for review.

📖 Book: {book_title}
🔑 Book ID: {book_id}

If you want to make manual changes, go to Supabase. 
Otherwise, click the button below to authorize the system to start writing chapters immediately."""
    )


def notify_chapter_ready(book_title: str, chapter_number: int, chapter_title: str, book_id: str, chapter_id: str = None):
    send_email(
        subject=f"📝 Chapter {chapter_number} Ready — {book_title}",
        book_id=book_id,
        chapter_id=chapter_id,
        action_type="chapter",
        body=f"""Hello Editor,

Chapter {chapter_number} of your book has been generated.

📖 Book: {book_title}
📑 Chapter: {chapter_number} — {chapter_title}
🔑 Book ID: {book_id}

Click the button below to approve this chapter and move to the next one."""
    )


def notify_ready_for_compile(book_title: str, book_id: str):
    send_email(
        subject=f"🎊 Book Ready for Assembly — {book_title}",
        book_id=book_id,
        action_type="final",
        body=f"""Hello Editor,

Great news! All chapters for your book have been approved.

📖 Book: {book_title}

Your final draft is now ready for professional assembly. Click the button below to generate your .docx and .txt files."""
    )


def notify_book_complete(book_title: str, book_id: str, download_info: str = ""):
    send_email(
        subject=f"🎉 Book Complete — {book_title}",
        body=f"""Hello Editor,

🎊 Your book has been fully generated and compiled!

📖 Book: {book_title}
🔑 Book ID: {book_id}
{download_info}

The final .docx file has been saved to the output directory and Supabase Storage.

Congratulations on completing your book!

Best regards,
Book Generation System"""
    )


def notify_paused(book_title: str, reason: str):
    send_email(
        subject=f"⏸️ Workflow Paused — {book_title}",
        body=f"""Hello Editor,

The book generation workflow has been paused.

📖 Book: {book_title}
⚠️ Reason: {reason}

Please take the required action to resume the workflow.

Best regards,
Book Generation System"""
    )


def notify_error(book_title: str, error: str):
    send_email(
        subject=f"❌ Error in Book Generation — {book_title}",
        body=f"""Hello,

An error occurred during book generation.

📖 Book: {book_title}
🔴 Error: {error}

Please check the system and try again.

Best regards,
Book Generation System"""
    )
