"""Emails about scheduled interviews (plain text + simple HTML), and a calendar file for the candidate."""
from datetime import datetime, timedelta
from html import escape
from typing import Optional
from zoneinfo import ZoneInfo

from app.core.config import settings


def when(dt: datetime) -> str:
    local = dt.astimezone(ZoneInfo(settings.INTERVIEW_TIMEZONE))
    return local.strftime("%A %d %B %Y, %I:%M %p").replace(" 0", " ") + " (Sri Lanka time)"


def _layout(title: str, body: str) -> str:
    return f"""<!doctype html><html><body style="margin:0;background:#f4f2ee;font-family:Arial,Helvetica,sans-serif;color:#1d1b24">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="padding:32px 12px"><tr><td align="center">
<table role="presentation" width="100%" style="max-width:560px;background:#fff;border:1px solid #e4dfd5;border-radius:16px">
<tr><td style="padding:28px 28px 8px;font-size:22px;font-weight:bold;color:#5b3df5">Skillaro</td></tr>
<tr><td style="padding:8px 28px 4px;font-size:19px;font-weight:bold">{escape(title)}</td></tr>
<tr><td style="padding:8px 28px 28px;font-size:15px;line-height:1.55">{body}</td></tr></table>
</td></tr></table></body></html>"""


def _button(href: str, label: str) -> str:
    return (f'<a href="{escape(href)}" style="background:#5b3df5;color:#fff;text-decoration:none;padding:12px 22px;'
            f'border-radius:10px;font-weight:bold;display:inline-block">{escape(label)}</a>')


def interview_link(invitation_id) -> str:
    return f"{settings.APP_URL.rstrip('/')}/mock-interview?invitation={invitation_id}"


def invited(inv) -> tuple:
    link = interview_link(inv.id)
    subject = f"Interview invitation: {inv.job_title} at {inv.company_name}"
    meet_text = f"\nLive call on Google Meet (if the company joins): {inv.meet_link}\n" if inv.meet_link else ""
    note_text = f"\nMessage from {inv.company_name}:\n{inv.note}\n" if inv.note else ""
    text = (f"Hi {inv.candidate_name},\n\n{inv.company_name} has invited you to an interview for {inv.job_title}.\n\n"
            f"When: {when(inv.scheduled_at)}, about {inv.duration_minutes} minutes\n"
            f"Format: a Skillaro AI interview with Elena ({inv.experience_level} {inv.target_role}). "
            f"It is recorded, {inv.company_name} may watch it live, and the results go to them.\n\nStart your interview (opens 15 minutes before): {link}\n"
            f"{meet_text}{note_text}\nGood luck!\n")
    meet_html = (f'<p>Live call on Google Meet, if the company joins: <a href="{escape(inv.meet_link)}" '
                 f'style="color:#5b3df5;font-weight:bold">{escape(inv.meet_link)}</a></p>') if inv.meet_link else ""
    note_html = (f'<p style="background:#f7f5ff;border-radius:10px;padding:12px 14px"><b>Message from '
                 f'{escape(inv.company_name)}:</b><br>{escape(inv.note)}</p>') if inv.note else ""
    html = _layout("You're invited to an interview", f"""
<p>Hi {escape(inv.candidate_name)},</p>
<p><b>{escape(inv.company_name)}</b> has invited you to an interview for <b>{escape(inv.job_title)}</b>.</p>
<p><b>When:</b> {escape(when(inv.scheduled_at))}, about {inv.duration_minutes} minutes<br>
<b>Format:</b> a Skillaro AI interview with Elena ({escape(inv.experience_level)} {escape(inv.target_role)}).
It is recorded, {escape(inv.company_name)} may watch it live, and the results go to them.</p>
<p style="margin:22px 0">{_button(link, "Start your AI interview")}</p>
<p style="color:#5a5663;font-size:13px">The button works from 15 minutes before the time. Log in with the account you applied with.</p>
{meet_html}{note_html}<p>Good luck!</p>""")
    return subject, text, html


def cancelled(inv) -> tuple:
    subject = f"Interview cancelled: {inv.job_title} at {inv.company_name}"
    text = (f"Hi {inv.candidate_name},\n\n{inv.company_name} cancelled the interview for {inv.job_title} "
            f"planned for {when(inv.scheduled_at)}. They may contact you with a new time.\n")
    html = _layout("Interview cancelled", f"""<p>Hi {escape(inv.candidate_name)},</p>
<p><b>{escape(inv.company_name)}</b> cancelled the interview for <b>{escape(inv.job_title)}</b> planned for
{escape(when(inv.scheduled_at))}. They may contact you with a new time.</p>""")
    return subject, text, html


def ics(inv, method: str = "REQUEST") -> Optional[str]:
    """A calendar entry for the candidate when Google Calendar isn't set up (Google sends its own otherwise)."""
    start = inv.scheduled_at.astimezone(ZoneInfo("UTC"))
    end = start + timedelta(minutes=inv.duration_minutes)
    fmt = "%Y%m%dT%H%M%SZ"
    description = f"Start your AI interview: {interview_link(inv.id)}"
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Skillaro//Interviews//EN", f"METHOD:{method}", "BEGIN:VEVENT",
        f"UID:{inv.id}@skillaro", f"DTSTAMP:{datetime.utcnow().strftime(fmt)}", f"DTSTART:{start.strftime(fmt)}",
        f"DTEND:{end.strftime(fmt)}", f"SUMMARY:Interview: {inv.job_title} at {inv.company_name}",
        f"DESCRIPTION:{description}", f"URL:{interview_link(inv.id)}",
        f"STATUS:{'CANCELLED' if method == 'CANCEL' else 'CONFIRMED'}", "END:VEVENT", "END:VCALENDAR", ""])


def applicant_link(inv) -> str:
    return f"{settings.APP_URL.rstrip('/')}/company/applicants?id={inv.application_id}"


def scheduled_for_company(inv, scheduler_name: str) -> tuple:
    """Confirmation for the company user who scheduled the interview (their login email)."""
    link = applicant_link(inv)
    subject = f"Interview scheduled: {inv.candidate_name} for {inv.job_title}"
    meet_text = f"Google Meet for a live conversation: {inv.meet_link}\n" if inv.meet_link else ""
    text = (f"Hi {scheduler_name},\n\nYou scheduled an interview with {inv.candidate_name} for {inv.job_title}.\n\n"
            f"When: {when(inv.scheduled_at)}, about {inv.duration_minutes} minutes\n"
            f"Format: Skillaro AI interview ({inv.experience_level} {inv.target_role}); it is recorded with the "
            f"candidate's agreement.\n{meet_text}\nWatch it live, and see the report and recording afterwards, here: {link}\n")
    meet_html = (f'<p>Google Meet for a live conversation: <a href="{escape(inv.meet_link)}" '
                 f'style="color:#5b3df5;font-weight:bold">{escape(inv.meet_link)}</a></p>') if inv.meet_link else ""
    html = _layout("Interview scheduled", f"""
<p>Hi {escape(scheduler_name)},</p>
<p>You scheduled an interview with <b>{escape(inv.candidate_name)}</b> for <b>{escape(inv.job_title)}</b>.</p>
<p><b>When:</b> {escape(when(inv.scheduled_at))}, about {inv.duration_minutes} minutes<br>
<b>Format:</b> a Skillaro AI interview ({escape(inv.experience_level)} {escape(inv.target_role)}), recorded with the
candidate's agreement.</p>
{meet_html}
<p style="margin:22px 0">{_button(link, "Open the applicant")}</p>
<p style="color:#5a5663;font-size:13px">You can watch it live there, and the report and recording appear when {escape(inv.candidate_name)} finishes.</p>""")
    return subject, text, html


def cancelled_for_company(inv) -> tuple:
    subject = f"Interview cancelled: {inv.candidate_name} for {inv.job_title}"
    text = (f"The interview with {inv.candidate_name} for {inv.job_title} planned for {when(inv.scheduled_at)} "
            f"is cancelled. {inv.candidate_name} has been told.\n")
    html = _layout("Interview cancelled", f"""<p>The interview with <b>{escape(inv.candidate_name)}</b> for
<b>{escape(inv.job_title)}</b> planned for {escape(when(inv.scheduled_at))} is cancelled.
{escape(inv.candidate_name)} has been told.</p>""")
    return subject, text, html
