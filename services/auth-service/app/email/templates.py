"""The emails Skillaro sends. Plain text plus a simple HTML version."""
from html import escape


def _layout(title: str, body_html: str) -> str:
    return f"""<!doctype html><html><body style="margin:0;background:#f4f2ee;font-family:Arial,Helvetica,sans-serif;color:#1d1b24">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="padding:32px 12px"><tr><td align="center">
<table role="presentation" width="100%" style="max-width:520px;background:#ffffff;border:1px solid #e4dfd5;border-radius:16px">
<tr><td style="padding:28px 28px 8px;font-size:22px;font-weight:bold;color:#5b3df5">Skillaro</td></tr>
<tr><td style="padding:8px 28px 4px;font-size:19px;font-weight:bold">{escape(title)}</td></tr>
<tr><td style="padding:8px 28px 28px;font-size:15px;line-height:1.55">{body_html}</td></tr>
</table>
<p style="font-size:12px;color:#8a8594;margin-top:16px">You received this because of activity on your Skillaro account.</p>
</td></tr></table></body></html>"""


def password_reset(name: str, link: str, minutes: int) -> tuple[str, str, str]:
    subject = "Reset your Skillaro password"
    text = (f"Hi {name},\n\nSomeone (hopefully you) asked to reset the password for your Skillaro account.\n"
            f"Open this link to choose a new password. It works once and expires in {minutes} minutes:\n\n{link}\n\n"
            "If you didn't ask for this, ignore this email: your password stays the same.\n")
    html = _layout("Reset your password", f"""
<p>Hi {escape(name)},</p>
<p>Someone (hopefully you) asked to reset the password for your Skillaro account.</p>
<p style="margin:24px 0"><a href="{escape(link)}" style="background:#5b3df5;color:#ffffff;text-decoration:none;padding:12px 22px;border-radius:10px;font-weight:bold;display:inline-block">Choose a new password</a></p>
<p style="color:#5a5663;font-size:13px">The link works once and expires in {minutes} minutes. If the button doesn't work, copy this address into your browser:<br><span style="word-break:break-all">{escape(link)}</span></p>
<p style="color:#5a5663;font-size:13px">If you didn't ask for this, ignore this email: your password stays the same.</p>""")
    return subject, text, html


def password_changed(name: str, app_url: str) -> tuple[str, str, str]:
    subject = "Your Skillaro password was changed"
    forgot = f"{app_url.rstrip('/')}/forgot-password"
    text = (f"Hi {name},\n\nThe password for your Skillaro account was just changed.\n\n"
            f"If this wasn't you, reset your password now: {forgot}\n")
    html = _layout("Your password was changed", f"""
<p>Hi {escape(name)},</p>
<p>The password for your Skillaro account was just changed.</p>
<p>If this wasn't you, <a href="{escape(forgot)}" style="color:#5b3df5;font-weight:bold">reset your password now</a>.</p>""")
    return subject, text, html
