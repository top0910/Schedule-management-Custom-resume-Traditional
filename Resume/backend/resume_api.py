from fastapi import APIRouter, Body
from pydantic import BaseModel
from typing import List
import json, os, re
from typing import Dict, Any
import requests
from openai import OpenAI
from dotenv import load_dotenv
import time
from datetime import datetime, timedelta
import pytz
import random

load_dotenv()

router = APIRouter(prefix="/resume", tags=["Resume"])

class Education(BaseModel):
    degree: str
    category: str
    from_year: str
    to_year: str
    location: str
    university: str

class Experience(BaseModel):
    role: str
    company: str
    from_date: str
    to_date: str
    location: str
    responsibilities: str

class Resume(BaseModel):
    name: str
    role_name: str
    email: str
    phone: str
    address: str
    linkedin: str
    profile_summary: str
    education: List[Education]
    experience: List[Experience]
    skills: str

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
MODEL_URL = os.getenv("MODEL_URL")
MODEL_NAME = os.getenv("MODEL_NAME")
RESUME_PATH = os.getenv("RESUME_PATH")
client = OpenAI()

COUNTS_DIR = "data/counts"
os.makedirs(COUNTS_DIR, exist_ok=True)

def increment_customize_count(resume_name: str):
    """Increment daily count for a given resume customization (CET timezone)."""
    try:
        # --- Use Central European Time ---
        cet = pytz.timezone("Europe/Warsaw")  # CET/CEST auto handled
        today = datetime.now(cet).strftime("%Y-%m-%d")

        count_path = os.path.join(COUNTS_DIR, f"{today}.json")

        # Load existing counts or start new
        if os.path.exists(count_path):
            with open(count_path, "r", encoding="utf-8") as f:
                counts = json.load(f)
        else:
            counts = {}

        # Normalize the name for consistent keys
        key = resume_name.strip().replace(" ", "_").lower()
        counts[key] = counts.get(key, 0) + 1

        # Save updated count
        with open(count_path, "w", encoding="utf-8") as f:
            json.dump(counts, f, indent=2, ensure_ascii=False)

    except Exception as e:
        print(f"⚠️ Failed to update count for {resume_name}: {e}")

def call_model(system_prompt: str, user_content: str) -> str:
    """Reusable helper using OpenAI SDK with retry logic."""
    for attempt in range(3):  # up to 3 retries
        try:
            response = client.chat.completions.create(
                model=MODEL_NAME,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_content},
                ],
            )
            return response.choices[0].message.content

        except Exception as e:
            if "rate_limit" in str(e).lower() or "429" in str(e):
                wait = 2 ** attempt
                print(f"⚠️ Rate limit hit. Retrying in {wait}s...")
                time.sleep(wait)
                continue
            else:
                raise e
    raise RuntimeError("Failed after 3 retries.")

@router.post("/coverletter")
def generate_cover_letter(payload: dict = Body(...)):
    """
    Generate a personalized cover letter from a resume and job description.
    """
    try:
        resume = payload.get("resume")
        job_description = payload.get("job_description", "")

        if not resume or not job_description:
            return {"error": "Missing resume or job_description"}

        # --- Build a compact structured prompt ---
        system_prompt = (
            "You are an expert career writer and HR communication specialist. "
            "Given a candidate's resume and a job description, write a concise, professional, "
            "and personalized cover letter tailored for that job.\n"
            "Rules:\n"
            "- Use a formal yet approachable tone.\n"
            "- Highlight the most relevant skills and experiences from the resume.\n"
            "- Align achievements to the key requirements of the job description.\n"
            "- Limit to 3–5 short paragraphs.\n"
            "- Do not include placeholders like [Company Name] or [Your Name] or even [Date]; fill them in using the given data.\n"
            "- Don't put any date in cover letter, and for Hiring manager's name, don't put specific name, but just mention as Hiring Manager\n"
            "- Return JSON with one key: cover_letter (as plain text)."
        )

        user_input = json.dumps(
            {
                "resume": resume,
                "job_description": job_description,
            },
            ensure_ascii=False,
        )

        # --- Call model ---
        response = json.loads(call_model(system_prompt, user_input))
        cover_letter = response.get("cover_letter", "")

        return {"cover_letter": cover_letter}

    except Exception as e:
        return {"error": str(e)}

@router.post("/customize")
def customize_resume(payload: dict = Body(...)):
    """
    Optimized resume customization with:
    1️⃣ Job info extracted once
    2️⃣ Separate API call for each experience responsibilities
    3️⃣ Summary rewrite
    4️⃣ Skills extension/reordering
    Produces same output as original, but far fewer tokens overall.
    """
    try:
        resume = payload.get("resume")
        job_description = payload.get("job_description", "")
        if not resume or not job_description:
            return {"error": "Missing resume or job_description"}

        job_extract_prompt = (
            f"My name is {resume.get('name')}.\n"
            "I am a senior software engineer with 8+ yeras of experience.\n"
            "I worked in 3 software consultant companies. Here is career history.\n"
            f"— first company : {resume.get('experience')[0]['company']} (IT service and consulting - client was in finance)\n"
            f"I worked there from {resume.get('experience')[0]['from_date']} – Present.\n"
            f"— second company : {resume.get('experience')[1]['company']} (IT service and consulting - client was in healthcare)\n"
            f"I worked there from {resume.get('experience')[1]['from_date']} – {resume.get('experience')[1]['to_date']}.\n"
            f"— third company : {resume.get('experience')[2]['company']} (IT service and consulting - client was in healthcare)\n"
            f"I worked there from {resume.get('experience')[2]['from_date']} – {resume.get('experience')[2]['to_date']}.\n"
            "Now I am looking for a new opportunity.\n"
            
            "Extract role_name (Should be simple and regular term, level should be always Senior -> role name should start from Senior and end with Engineer: Senior *** Engineer, *** should be one word -> if it's something like machine learning -> be in one word like ML) and company name from job description\n"
            "According to the job description, generate a whole professional resume which can be great fit for this role.\n"
	        "You must give me a production-ready resume, no drafts, no fill-gaps or anything else\n"
            "Here are some requirements you have to consider in resume generation.\n"
            "- First company experience should express a strong senior level of engineer - including system design ownership, architectural decision-making, tradeoff discussions, scale numbers (traffic, dataset size, concurrency etc), Mentoring experience\n"
            "- Second company experience should express a mid-senior level of engineer\n"
            "- Third company experience should express a mid level of engineer\n"
            "— according to job description, find the main stack and focus in that stack while generating the resume.\n"
            "— must contain all key abilities that mentioned in job description.\n"
            "- Don't contain company name or period in experience\n"
            "- Don't add too many soft impacts, should feel technically authoritative\n"
            "— contain more related key abilities and stacks that can be helpful according to the job description.\n"
            "— find the main industry of the company and make experiences related them.\n"
            "- generate experiences by sentence by sentence (professional, clear, detail).\n"
            "- Write bullet points in this formula : Strong action verb + technical implementation + business problem + measurable impact, but don't miss technical specificity\n"
            "- Explain the problem briefly, and mention domain context (healthcare? fintech? adtech?) - For consulting companies, you can create a similar domain from job description -- !!This is VERY IMPORTANT!!"
            "- Add key terms and words from specific domain determined for each company experience, and position domain as experience, not identity -> keep it broad in summary, domain-specific details in experience section\n"
            "- For first company experience, do not leverage tool-based thinking, but need to show system-level thinking (you understand how all pieces connect, you designed the architecture holistically, you think in layers - API gateway / entry point, authentication layer, microservices, message queues, caching, data processing layer, data warehouse, monitoring & observability, CI/CD pipeline)"
            "- For first company experience, Add large-scale system description (like event-driven architecture, message queues, caching, observability, security etc)\n"
            "- When writing security statements, always mention teh mechanism and follow fomula of Security Layer -> Implementation Detail -> Risk Reduced\n"
            "- For first company experience and technical skills section, must add things like messaging tech(kafka? rabbitmq?), caching(Redis), cloud services(EC2, ECS, RDS, S3), observability tooling details, CI/CD tooling (Github Actions ? Jenkins?), testing strategies and tools based on main tech stack, Docker/Kubernetes, Infrastructure as code, horizontal scaling, load balancing, transactional patterns (idempotency, eventual consistency), Saga / CQRS, API Gateway - Adding all of these techniques are MANDITARY even if they're not mentioned in job description -- !!VERY IMPORTANT!!\n"
            "- For api related bullets, add specificity (idempotent, versioned, secured with Oauth2, rate limited, event-driven fallback etc)"
            "- For first company experience, mention decisions about architectural tradeoff in first or second bullet point\n"
            "- For first company experience, mention leadership impact (how many engineers? did you define architecture standards? did you own roadmap?)"
            "— for the last company (first company), must generate over 15 experience bullet points -- !!VERY IMPORTANT!!\n"
            "- for the other companies, must generate over 10 experience bullet points -- !!VERY IMPORTANT!!\n"
            "- must keep each experience bullet point more than 15 words in length\n"
            "- never make short experience bullet points for older companies\n"
            "— add numbers like measurement, version and so on wherever they make the impact clear and credible - Include mix technical impact + business impact, not only percentage but also absolute numbers, latency reduction, cost savings, downtime hours reduced, SLA improvement etc, but don't add FAANG-scale or Petabyte-scale data, also avoid too many % improvements\n"
            "- When using performance metrics, include at least one of Baseline, Load Context, Technical Mechanism, Business Relvance - Formula for metrics would be technical action -> measured changed -> under condition -> business impact\n"
            "- For system architecture scale, add descriptions like explanation of scaling strategy, database sharding or indexing strategies, horizontal scaling explanation or load balancing strategy"
            "- Don't add any quote or dash mark at the beginning of each sentence\n"
            "— make more professional and clear summary that is clear and strong, not too long - which includes 4 things: declares domain of expertise, mention scale, show architectural ownership, connects to business domains - including distributed systems, high-throughput platforms, even-driven architecture and production-scale systems - You can use two paragraphs - must be in detailed shortened form of experience in a senior level\n"
            "- You can use this structure for summary: Role Identity + Core Expertise + Scale + Architecture Ownership + Domain - also need to add years of experience, type of system built, technical specialization"
            "— make professional resume which can be passed by ATS.\n"
            "- Highlight tech stack (in bold font, A skill can be a framework, a library, strategy, cloud service, third party tool or anything technical related things)\n"
            "— resume need to be separated by summary, technical skills, experiences sections.\n"
            "- align the title of most recent position to closely match the job description.\n"
            "- never mention the target company's name inside the summary or experience sections\n"
            "- Use a variety of popular strong action verbs at the start of experience bullet points — no repeating verbs\n"
            "- Avoid overuse of capitalization inside sentences\n"
            "- Avoid using repetitive phrases\n"
            "- Order experience bullet points by their prioritize - architecture, scale, performance, reliability, ownership, cost optimization, tradeoffs, but don't repeat same ideas multiple times in one company experience.\n"
            "- Review every bullet point, and rewrite if it is too generic or too vague - try to make every bullet points detailed and concrete\n"
            "Top 10 Resume Phrases to Avoid\n"
            "1. 'Responsible for...' : Try action verbs like 'Led','Delivered' or 'Drove' instead.\n"
            "2. 'Team player' : Illustrate with how you collaborated or supported your team.\n"
            "3. 'Detail-oriented' : Demonstrate it through examples-like catching errors or streamlining processes.\n"
            "4. 'Hard worker' : Show results that prove your effort (e.g.,'Completed 12 projects in 6 months').\n"
            "5. 'Excellent communication skills' : Mention public speaking, reports, or client-facing achievements.\n"
            "6. 'Results-driven' : Back it up with specific outcomes - 'Increased engagement by 35%'.\n"
            "7. 'Synergy' : Use real terms like 'cross-functional collaboration' or 'co-led initiative'.\n"
            "8. 'Self-starter' : Point to something you launched, fixed, or improved on your own.\n"
            "9. 'Go-getter' : Describe initiative - 'Took on new product area and led beta testing'.\n"
            "10. 'Proven track record' : Support it with facts - 'Drove 40% growth over the last 2 quarters'.\n"
            "Complimentary close & signature\n"
            "Group skills into different categories, Show Group name first, and show a linebreak, and then a tab padding, after that please show skills\n"
            "Add these skills default to skills section (put the exact tool or framework name for these default skills) -> messaging tech(kafka? rabbitmq?), caching(Redis), cloud services(EC2, ECS, RDS, S3), observability tooling details, CI/CD tooling (Github Actions ? Jenkins?), testing strategies and tools based on main tech stack, Docker/Kubernetes, Infrastructure as code, horizontal scaling, load balancing, transactional patterns (idempotency, eventual consistency), Saga / CQRS, API Gateway"
            "Display in bold font for group names\n"
            "Add another line break between Groups\n"
            "Determine group names like this (this is an example): Programming Languages, Backend Frameworks, Frontend Frameworks, API Technologies, Serverless and Cloud Functions, Databases, DevOps, Cloud & Infrastructure, Other\n"
            "Sum up similar groups together when the number of skils in those groups are small -> likely less than 3\n"
            "Give me in this format -> [Group 1]: [Group 1 skills] [line break] [Group 2]: [Group 2 skills] [line break] ...\n"
            "Replace Group 1 or Grop 2 etc as Group name you determined, and add skills in that category\n"
            "Show skills as comma-seperated in same group\n"
            "According to the these requirements, generate a professional summary (JSON key: 'profile_summary'), experience (JSON key: first company experience: 'experience1', second company experience: 'experience2', third company experience: 'experience3') and skills(JSON key: 'skills')."
            "And include role name in response with JSON key of 'role_name', company name with 'company_name'\n"
            "Make sure that experience1, experience2, experience3 and skills -> they all must be a text with '\n' for line break.\n"
            "Make line break for each bullet points in experience. Don't add any bullet point mark.\n"
	        "Please make sure before you finish generating: 1. Experience bullet point numbers (over 10 at least), 2. Highlight the key skills, 3. Ensure all skills mentioned in job description are in Skills section \n"
            "Give me responpse in a JSON format.\n"
        )
        job_info = json.loads(call_model(job_extract_prompt, job_description))

        bullets = [
            b.strip("•-\u2022\t ") for b in (job_info.get('experience1') or "").splitlines() if b.strip()
        ]

        if len(bullets) < 5:
            raise RuntimeError("GPT error! Generate again.")


        # --- Merge and return ---
        updated_resume = resume.copy()
        updated_resume["profile_summary"] = job_info.get('profile_summary')
        updated_resume["experience"][0]["responsibilities"] = job_info.get('experience1')
        updated_resume["experience"][1]["responsibilities"] = job_info.get('experience2')
        updated_resume["experience"][2]["responsibilities"] = job_info.get('experience3')
        updated_resume["experience"][0]["role"] = job_info.get('role_name')
        updated_resume["skills"] = job_info.get('skills')
        updated_resume["role_name"] = job_info.get('role_name')
        updated_resume["apply_company"] = job_info.get('company_name')
        updated_resume["method"] = "Tymon"


        resume_name = resume.get("name", "unknown_user")
        increment_customize_count(resume_name)


        return updated_resume

    except Exception as e:
        return {"error": str(e)}
        
@router.post("/")
def save_resume(resume: Resume):
    os.makedirs(RESUME_PATH, exist_ok=True)
    filename = f"{RESUME_PATH}/resume_{resume.name.replace(' ', '_').lower()}.json"
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(resume.dict(), f, indent=2, ensure_ascii=False)
    return {"message": f"Resume saved as {filename}", "success": True}


@router.get("/{name}")
def get_resume(name: str):
    filename = f"{RESUME_PATH}/resume_{name.replace(' ', '_').lower()}.json"
    if not os.path.exists(filename):
        return {"error": "Resume not found"}
    with open(filename, "r", encoding="utf-8") as f:
        return json.load(f)

@router.get("/")
def list_resumes():
    """List available saved resumes."""
    os.makedirs(RESUME_PATH, exist_ok=True)
    files = [f for f in os.listdir(RESUME_PATH) if f.startswith("resume_") and f.endswith(".json")]
    names = [f.replace("resume_", "").replace(".json", "").replace("_", " ").title() for f in files]
    return {"resumes": names}

from fastapi.responses import StreamingResponse
from io import BytesIO
from reportlab.lib.pagesizes import A4
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, HRFlowable,
    ListFlowable, ListItem
)
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib import colors
import html

from reportlab.platypus import BaseDocTemplate, PageTemplate, Frame, Table, TableStyle, KeepTogether, Flowable, FrameBreak
from reportlab.lib.units import mm

def markdown_to_html_bold(text: str) -> str:
    """Convert Markdown-style bold (**text**) into HTML <b>text</b> tags."""
    if not text:
        return ""
    # Replace pairs of **text** with <b>text</b>
    return re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", text)

def apply_style_variant(style_id: int):
    """Return color, font, and layout settings based on style_id."""
    if style_id == 1:
        return dict(font="Helvetica", accent=colors.HexColor("#007bff"), line_thickness=0.6)
    elif style_id == 2:
        return dict(font="Courier", accent=colors.HexColor("#ff6600"), line_thickness=0.7)
    elif style_id == 3:
        return dict(font="Times-Roman", accent=colors.HexColor("#28a745"), line_thickness=0.8)
    elif style_id == 4:
        return dict(font="Helvetica-Oblique", accent=colors.HexColor("#6610f2"), line_thickness=0.7)
    elif style_id == 5:
        return dict(font="Times-Italic", accent=colors.HexColor("#16a085"), line_thickness=0.5)
    elif style_id == 6:
        return dict(font="Helvetica", accent=colors.HexColor("#dc3545"), line_thickness=0.9)
    else:  # style_id == 7
        return dict(font="Helvetica", accent=colors.HexColor("#17a2b8"), line_thickness=0.6)

def _as_markdown_html(text: str, with_breaks: bool = True) -> str:
    """
    EXACT SAME METHOD as your current code:
    - markdown_to_html_bold()
    - html.escape(... quote=False)
    - replace escaped <b> back to real <b>
    - replace \n to <br/> (only when requested)
    """
    t = markdown_to_html_bold(text or "")
    t = html.escape(t, quote=False).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")
    if with_breaks:
        t = t.replace("\n", "<br/>")
    return t


def _bullets_from_responsibilities(responsibilities: str) -> List[str]:
    return [b.strip("•-\u2022\t ") for b in (responsibilities or "").splitlines() if b.strip()]


def _build_header(story: list, resume: Resume, st_name, st_title, st_p, style):
    story.append(Paragraph(html.escape(resume.name or ""), st_name))
    story.append(Spacer(1, 4))
    story.append(Paragraph(html.escape(resume.role_name or ""), st_title))

    contact = " | ".join([x for x in [resume.email, resume.phone, resume.address] if x])
    if contact:
        story.append(Paragraph(html.escape(contact), st_p))
    if resume.linkedin:
        story.append(Paragraph(f"<a href='{html.escape(resume.linkedin)}'>{html.escape(resume.linkedin)}</a>", st_p))

    story.append(Spacer(1, 10))
    story.append(HRFlowable(
        width="100%",
        color=style["accent"],
        thickness=style["line_thickness"],
        spaceBefore=6,
        spaceAfter=10
    ))


def _add_summary(story: list, resume: Resume, st_section, st_p):
    if resume.profile_summary:
        story.append(Paragraph("Profile Summary", st_section))
        story.append(Paragraph(_as_markdown_html(resume.profile_summary, with_breaks=True), st_p))


def _add_education(story: list, resume: Resume, st_section, st_p):
    if resume.education:
        story.append(Paragraph("Education", st_section))
        for edu in resume.education:
            text = (
                f"<b>{html.escape(edu.degree)}</b> in <b>{html.escape(edu.category)}</b> – {html.escape(edu.university)} "
                f"({html.escape(edu.from_year)}–{html.escape(edu.to_year)})"
                f"<br/>{html.escape(edu.location)}"
            )
            story.append(Paragraph(text, st_p))
            story.append(Spacer(1, 4))


def _add_experience(story: list, resume: Resume, st_section, st_p, st_bullet):
    if resume.experience:
        story.append(Paragraph("Professional Experience", st_section))
        for exp in resume.experience:
            story.append(Paragraph(
                f"<b>{html.escape(exp.role)}</b> – {html.escape(exp.company)} "
                f"({html.escape(exp.from_date)}–{html.escape(exp.to_date)})", st_p))
            if exp.location:
                story.append(Paragraph(html.escape(exp.location), st_p))
            story.append(Spacer(1, 4))

            bullets = _bullets_from_responsibilities(exp.responsibilities)
            if bullets:
                story.append(ListFlowable(
                    [
                        ListItem(
                            Paragraph(
                                html.escape(markdown_to_html_bold(line), quote=False)
                                    .replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>"),
                                st_bullet
                            )
                        )
                        for line in bullets
                    ],
                    bulletType="bullet",
                    bulletFontName="Helvetica",
                    bulletFontSize=8.5,
                    leftIndent=10,
                    bulletIndent=0
                ))
            story.append(Spacer(1, 8))


def _add_skills(story: list, resume: Resume, st_section, st_p):
    if resume.skills:
        story.append(Paragraph("Skills", st_section))
        story.append(Paragraph(_as_markdown_html(resume.skills, with_breaks=True), st_p))


# -----------------------------
# Visual helpers for advanced templates
# -----------------------------
class _Card(Flowable):
    """Rounded card container for template 9 (Modern Cards)."""
    def __init__(self, width, content_flowables, accent_color):
        super().__init__()
        self.width = width
        self.content = content_flowables
        self.accent = accent_color
        self.pad = 8
        self._h = 0

    def wrap(self, availWidth, availHeight):
        w = min(self.width, availWidth)
        h = self.pad * 2
        for f in self.content:
            _, fh = f.wrap(w - 2 * self.pad, availHeight)
            h += fh
        self._h = h
        return w, h

    def draw(self):
        c = self.canv
        w = self.width
        h = self._h
        c.saveState()
        c.setStrokeColor(self.accent)
        c.setLineWidth(0.8)
        c.setFillColor(colors.HexColor("#f7f8fa"))
        c.roundRect(0, 0, w, h, 10, stroke=1, fill=1)
        y = h - self.pad
        for f in self.content:
            fw, fh = f.wrap(w - 2 * self.pad, 10_000)
            y -= fh
            f.drawOn(c, self.pad, y)
        c.restoreState()


def _draw_header_band(accent_color, height_pt=55):
    def _on_page(canvas, doc):
        canvas.saveState()
        canvas.setFillColor(accent_color)
        canvas.rect(0, A4[1] - height_pt, A4[0], height_pt, stroke=0, fill=1)
        canvas.restoreState()
    return _on_page


# -----------------------------
# Template Implementations (1..10)
# Each returns a BytesIO buffer with the PDF.
# -----------------------------
def _template_1_classic(resume: Resume, style, st_name, st_title, st_p, st_section, st_bullet) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=40, leftMargin=40, topMargin=50, bottomMargin=50)
    story = []
    _build_header(story, resume, st_name, st_title, st_p, style)
    _add_summary(story, resume, st_section, st_p)
    _add_education(story, resume, st_section, st_p)
    _add_experience(story, resume, st_section, st_p, st_bullet)
    _add_skills(story, resume, st_section, st_p)
    doc.build(story)
    buffer.seek(0)
    return buffer


def _template_2_sidebar_two_column(resume: Resume, style, st_name, st_title, st_p, st_section, st_bullet) -> BytesIO:
    buffer = BytesIO()

    doc = BaseDocTemplate(buffer, pagesize=A4, leftMargin=30, rightMargin=30, topMargin=40, bottomMargin=40)
    page_w, page_h = A4

    gutter = 10
    sidebar_w = 0.30 * (page_w - doc.leftMargin - doc.rightMargin)
    main_w = (page_w - doc.leftMargin - doc.rightMargin) - sidebar_w - gutter

    # --- Page 1 frames (two-column) ---
    sidebar = Frame(
        doc.leftMargin,
        doc.bottomMargin,
        sidebar_w,
        page_h - doc.topMargin - doc.bottomMargin,
        id="sidebar"
    )
    main = Frame(
        doc.leftMargin + sidebar_w + gutter,
        doc.bottomMargin,
        main_w,
        page_h - doc.topMargin - doc.bottomMargin,
        id="main"
    )

    # --- Page 2+ frame (single-column full width) ---
    full = Frame(
        doc.leftMargin,
        doc.bottomMargin,
        page_w - doc.leftMargin - doc.rightMargin,
        page_h - doc.topMargin - doc.bottomMargin,
        id="full"
    )

    # IMPORTANT: autoNextPageTemplate makes page 2+ switch automatically
    tpl_first = PageTemplate(id="two_col_first", frames=[sidebar, main], autoNextPageTemplate="single_col")
    tpl_next = PageTemplate(id="single_col", frames=[full])

    doc.addPageTemplates([tpl_first, tpl_next])

    sb_h = ParagraphStyle("sb_h", fontName="Helvetica-Bold", fontSize=11.5, leading=13.5, textColor=style["accent"], spaceAfter=6)
    sb_p = ParagraphStyle("sb_p", fontName=style["font"], fontSize=9.8, leading=12)

    # --- Sidebar story (only exists on page 1, because only page 1 has sidebar frame) ---
    s_story = []
    s_story.append(Paragraph(html.escape(resume.name or ""), ParagraphStyle("sb_name", fontName="Helvetica-Bold", fontSize=13, leading=15, textColor=style["accent"])))
    if resume.role_name:
        s_story.append(Paragraph(html.escape(resume.role_name), ParagraphStyle("sb_role", fontName="Helvetica-Oblique", fontSize=10, leading=12)))
    s_story.append(Spacer(1, 10))

    s_story.append(Paragraph("Contact", sb_h))
    for line in [resume.email, resume.phone, resume.address]:
        if line:
            s_story.append(Paragraph(html.escape(line), sb_p))
    if resume.linkedin:
        s_story.append(Paragraph(f"<a href='{html.escape(resume.linkedin)}'>{html.escape(resume.linkedin)}</a>", sb_p))
    s_story.append(Spacer(1, 12))

    if resume.skills:
        s_story.append(Paragraph("Skills", sb_h))
        for ln in (resume.skills or "").splitlines():
            if ln.strip():
                s_story.append(Paragraph(_as_markdown_html(ln, with_breaks=False), sb_p))

    # --- Main story (page 1 starts in main frame, then page 2+ becomes full width automatically) ---
    m_story = []
    _add_summary(m_story, resume, st_section, st_p)
    _add_experience(m_story, resume, st_section, st_p, st_bullet)
    _add_education(m_story, resume, st_section, st_p)

    story = s_story + [FrameBreak()] + m_story
    doc.build(story)

    buffer.seek(0)
    return buffer


def _template_3_header_band_blocks(resume: Resume, style, st_name, st_title, st_p, st_section, st_bullet) -> BytesIO:
    buffer = BytesIO()

    HEADER_HEIGHT = 95  # increase height

    doc = BaseDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=40,
        rightMargin=40,
        topMargin=HEADER_HEIGHT + 15,
        bottomMargin=45
    )

    frame = Frame(
        doc.leftMargin,
        doc.bottomMargin,
        A4[0] - doc.leftMargin - doc.rightMargin,
        A4[1] - doc.topMargin - doc.bottomMargin,
        id="main"
    )

    # Ensure the header is applied to all pages by using `onPage`
    doc.addPageTemplates([PageTemplate(id="band", frames=[frame], onPage=_draw_header_band(style["accent"], height_pt=HEADER_HEIGHT))])

    st_name_band = ParagraphStyle(
        "name_band",
        fontName=style["font"],
        fontSize=20,
        leading=24,
        textColor=colors.white,
        spaceAfter=6
    )
    st_title_band = ParagraphStyle(
        "title_band",
        fontName="Helvetica-Oblique",
        fontSize=11.5,
        leading=14,
        textColor=colors.white,
        spaceAfter=8
    )

    # A small "section header bar" style. This is a tiny 1-row table only.
    st_section_bar = ParagraphStyle(
        "section_bar",
        fontName="Helvetica-Bold",
        fontSize=12.5,
        leading=15,
        textColor=colors.white,
        spaceBefore=10,
        spaceAfter=0
    )

    def section_bar(title: str):
        # Small table row (always fits), does not contain huge content.
        t = Table([[Paragraph(html.escape(title), st_section_bar)]], colWidths=[A4[0] - doc.leftMargin - doc.rightMargin])
        t.setStyle(TableStyle([  
            ("BACKGROUND", (0, 0), (-1, -1), style["accent"]),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))
        return t

    story = []

    # --- Header inside band (same approach for all pages) ---
    story.append(Spacer(1, -HEADER_HEIGHT + 10))
    story.append(Paragraph(html.escape(resume.name or ""), st_name_band))
    if resume.role_name:
        story.append(Paragraph(html.escape(resume.role_name or ""), st_title_band))

    contact = " | ".join([x for x in [resume.email, resume.phone, resume.address] if x])
    if contact:
        story.append(Paragraph(
            html.escape(contact),
            ParagraphStyle("band_contact", fontName=style["font"], fontSize=9.8, leading=12, textColor=colors.white)
        ))
    if resume.linkedin:
        story.append(Paragraph(
            f"<a color='white' href='{html.escape(resume.linkedin)}'>{html.escape(resume.linkedin)}</a>",
            ParagraphStyle("band_link", fontName=style["font"], fontSize=9.8, leading=12, textColor=colors.white)
        ))

    story.append(Spacer(1, 22))

    # --- Summary ---
    if resume.profile_summary:
        story.append(section_bar("Profile Summary"))
        story.append(Spacer(1, 6))
        story.append(Paragraph(_as_markdown_html(resume.profile_summary, with_breaks=True), st_p))
        story.append(Spacer(1, 10))

    # --- Experience (NO TABLE WRAPPING around long content) ---
    if resume.experience:
        story.append(section_bar("Professional Experience"))
        story.append(Spacer(1, 8))

        for exp in resume.experience:
            # job header line
            story.append(Paragraph(
                f"<b>{html.escape(exp.role)}</b> — {html.escape(exp.company)} "
                f"({html.escape(exp.from_date)}–{html.escape(exp.to_date)})",
                st_p
            ))
            if exp.location:
                story.append(Paragraph(html.escape(exp.location), st_p))
            story.append(Spacer(1, 4))

            bullets = _bullets_from_responsibilities(exp.responsibilities)
            if bullets:
                # EXACT SAME bullet method you already use
                story.append(ListFlowable(
                    [
                        ListItem(Paragraph(
                            html.escape(markdown_to_html_bold(line), quote=False)
                                .replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>"),
                            st_bullet
                        )) for line in bullets
                    ],
                    bulletType="bullet",
                    bulletFontName="Helvetica",
                    bulletFontSize=8.5,
                    leftIndent=10,
                    bulletIndent=0
                ))
            story.append(Spacer(1, 10))

    # --- Education ---
    if resume.education:
        story.append(section_bar("Education"))
        story.append(Spacer(1, 6))
        for edu in resume.education:
            text = (
                f"<b>{html.escape(edu.degree)}</b> in <b>{html.escape(edu.category)}</b> — {html.escape(edu.university)} "
                f"({html.escape(edu.from_year)}–{html.escape(edu.to_year)})"
                f"<br/>{html.escape(edu.location)}"
            )
            story.append(Paragraph(text, st_p))
            story.append(Spacer(1, 4))
        story.append(Spacer(1, 6))

    # --- Skills ---
    if resume.skills:
        story.append(section_bar("Skills"))
        story.append(Spacer(1, 6))
        story.append(Paragraph(_as_markdown_html(resume.skills, with_breaks=True), st_p))

    doc.build(story)
    buffer.seek(0)
    return buffer

def _template_4_executive_minimal(resume: Resume, style) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=55,
        leftMargin=55,
        topMargin=60,
        bottomMargin=60
    )

    st_name = ParagraphStyle(
        "name_min",
        fontName=style["font"],
        fontSize=20,
        leading=24,
        spaceAfter=10,
        textColor=style["accent"]
    )
    st_title = ParagraphStyle("title_min", fontName="Helvetica-Oblique", fontSize=11.5, leading=14, spaceAfter=10)
    st_p = ParagraphStyle("p_min", fontName=style["font"], fontSize=10.2, leading=14)
    st_section = ParagraphStyle("h2_min", fontName="Helvetica-Bold", fontSize=13, leading=16, spaceBefore=14, spaceAfter=6, textColor=style["accent"])
    st_bullet = ParagraphStyle("bullet_min", fontName=style["font"], fontSize=10.2, leading=14, leftIndent=14)

    story = []
    story.append(Paragraph(html.escape(resume.name or ""), st_name))
    story.append(Paragraph(html.escape(resume.role_name or ""), st_title))

    contact = " • ".join([x for x in [resume.email, resume.phone, resume.address] if x])
    if contact:
        story.append(Paragraph(html.escape(contact), st_p))
    if resume.linkedin:
        story.append(Paragraph(f"<a href='{html.escape(resume.linkedin)}'>{html.escape(resume.linkedin)}</a>", st_p))

    story.append(Spacer(1, 16))

    # Summary (first 3–4 lines only for clarity)
    if resume.profile_summary:
        story.append(Paragraph("Summary", st_section))
        lines = [ln.strip() for ln in resume.profile_summary.splitlines() if ln.strip()]
        story.append(Paragraph(_as_markdown_html("\n".join(lines[:4]), with_breaks=True), st_p))

    # Experience (without minimization)
    if resume.experience:
        story.append(Paragraph("Experience", st_section))
        for exp in resume.experience:
            story.append(Paragraph(f"<b>{html.escape(exp.role)}</b> — {html.escape(exp.company)}", st_p))
            story.append(Paragraph(f"{html.escape(exp.from_date)}–{html.escape(exp.to_date)}", ParagraphStyle("date_min", fontName=style["font"], fontSize=9.4, leading=12)))
            bullets = _bullets_from_responsibilities(exp.responsibilities)
            if bullets:
                story.append(ListFlowable(
                    [
                        ListItem(
                            Paragraph(
                                html.escape(markdown_to_html_bold(line), quote=False)
                                    .replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>"),
                                st_bullet
                            )
                        )
                        for line in bullets
                    ],
                    bulletType="bullet",
                    bulletFontName="Helvetica",
                    bulletFontSize=8.5,
                    leftIndent=10,
                    bulletIndent=0
                ))
            story.append(Spacer(1, 10))

    # Skills (without minimization)
    if resume.skills:
        story.append(Paragraph("Core Skills", st_section))
        tokens = []
        for ln in (resume.skills or "").splitlines():
            for part in re.split(r"[,\u2022•|/]", ln):
                t = part.strip()
                if t:
                    tokens.append(t)
        story.append(Paragraph(_as_markdown_html(" • ".join(tokens[:40]), with_breaks=False), st_p))

    # Education
    if resume.education:
        story.append(Paragraph("Education", st_section))
        for edu in resume.education:
            story.append(Paragraph(f"{html.escape(edu.degree)} — {html.escape(edu.university)}", st_p))
            story.append(Paragraph(f"{html.escape(edu.from_year)}–{html.escape(edu.to_year)}", st_p))

    doc.build(story)
    buffer.seek(0)
    return buffer

import textwrap

def wrap_text(text, line_length):
    """Wrap text to fit a specific line length."""
    return "\n".join(textwrap.fill(text, width=line_length).splitlines())

def _group_skills(skills_text: str) -> dict:
    """
    Extract skills and their categories dynamically from the provided string.
    Returns a dictionary of categories and their respective skills.
    """
    grouped_skills = {}
    # Regular expression to match category names and their associated skills
    pattern = r"\*\*(.*?)\*\*:\s*(.*?)(?=\n\s*\*\*|\Z)"
    
    # Find all matches using regex
    matches = re.findall(pattern, skills_text, re.DOTALL)

    for match in matches:
        category, skills = match
        skills_list = [s.strip() for s in skills.split(',')]
        grouped_skills[category] = skills_list

    return grouped_skills


def _template_5_skills_matrix(resume: Resume, style, st_name, st_title, st_p, st_section, st_bullet) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=40, leftMargin=40, topMargin=50, bottomMargin=50)
    story = []

    _build_header(story, resume, st_name, st_title, st_p, style)
    _add_summary(story, resume, st_section, st_p)

    story.append(Paragraph("Skills Matrix", st_section))

    # Group skills dynamically
    grouped_skills = _group_skills(resume.skills)

    # Convert grouped skills into a list for the table
    data = [["Category", "Skills"]]
    for category, skills in grouped_skills.items():
        # Apply line breaks to category and skills
        wrapped_category = wrap_text(category, 20)  # 25 characters max per line in Category
        wrapped_skills = wrap_text(", ".join(skills), 75)  # 80 characters max per line in Skills

        # Convert bold text (**TEXT**) into <b>TEXT</b>
        skills_bold = [re.sub(r"\*\*(.*?)\*\*", r"\1", skill) for skill in wrapped_skills.split("\n")]
        
        data.append([wrapped_category, "\n".join(skills_bold)])

    # Table with wrapping enabled, limit column width and force word wrap
    table = Table(data, colWidths=[0.25 * (A4[0] - 80), 0.75 * (A4[0] - 80)])  # max width for skills column
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), style["accent"]),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.lightgrey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 1), (-1, -1), style["font"]),
        ("FONTSIZE", (0, 1), (-1, -1), 9.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("WORDSPACE", (0, 0), (-1, -1), 2),  # Word spacing for readability
        ("ALIGN", (1, 0), (-1, -1), "LEFT"),  # Left align the text
        ("WRAP", (1, 0), (-1, -1)),  # Wrap text in "Skills" column
        ("MAXSIZE", (1, 0), (-1, -1), 200),  # Max width for Skills column to prevent overflow
    ]))
    story.append(table)
    story.append(Spacer(1, 10))

    _add_experience(story, resume, st_section, st_p, st_bullet)
    _add_education(story, resume, st_section, st_p)

    doc.build(story)
    buffer.seek(0)
    return buffer

def _template_6_projects_case_study(resume: Resume, style, st_name, st_title, st_p, st_section, st_bullet) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=40, leftMargin=40, topMargin=50, bottomMargin=50)
    story = []

    _build_header(story, resume, st_name, st_title, st_p, style)
    _add_summary(story, resume, st_section, st_p)

    story.append(Paragraph("Skills Matrix", st_section))

    # Group skills dynamically
    grouped_skills = _group_skills(resume.skills)

    # Convert grouped skills into a list for the table
    data = [["Category", "Skills"]]
    for category, skills in grouped_skills.items():
        # Apply line breaks to category and skills
        wrapped_category = wrap_text(category, 25)  # 25 characters max per line in Category
        wrapped_skills = wrap_text(", ".join(skills), 80)  # 80 characters max per line in Skills

        # Convert bold text (**TEXT**) into <b>TEXT</b>
        skills_bold = [re.sub(r"\*\*(.*?)\*\*", r"<b>\1</b>", skill) for skill in wrapped_skills.split("\n")]
        
        data.append([wrapped_category, "\n".join(skills_bold)])

    # Table with wrapping enabled, limit column width and force word wrap
    table = Table(data, colWidths=[0.25 * (A4[0] - 80), 0.75 * (A4[0] - 80)])  # max width for skills column
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), style["accent"]),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.lightgrey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 1), (-1, -1), style["font"]),
        ("FONTSIZE", (0, 1), (-1, -1), 9.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("WORDSPACE", (0, 0), (-1, -1), 2),  # Word spacing for readability
        ("ALIGN", (1, 0), (-1, -1), "LEFT"),  # Left align the text
        ("WRAP", (1, 0), (-1, -1)),  # Wrap text in "Skills" column
        ("MAXSIZE", (1, 0), (-1, -1), 200),  # Max width for Skills column to prevent overflow
        ("KEEPTOGETHER", (0, 0), (-1, -1), 0),  # Remove KeepTogether to allow content to flow
    ]))
    story.append(table)
    story.append(Spacer(1, 10))

    _add_experience(story, resume, st_section, st_p, st_bullet)
    _add_education(story, resume, st_section, st_p)

    doc.build(story)
    buffer.seek(0)
    return buffer

def _template_7_timeline(resume: Resume, style, st_name, st_title, st_p, st_section, st_bullet) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=40, leftMargin=40, topMargin=50, bottomMargin=50)
    story = []

    _build_header(story, resume, st_name, st_title, st_p, style)
    _add_summary(story, resume, st_section, st_p)

    story.append(Paragraph("Experience", st_section))

    # Create table data for experience (including start and end dates)
    experience_data = [["Role", "Company", "Date"]]

    for exp in resume.experience:
        # Wrap the date range to avoid overflow
        wrapped_date = wrap_text(f"{exp.from_date} - {exp.to_date}", 25)  # Wrap date to 25 characters max

        experience_data.append([exp.role, exp.company, wrapped_date])

    # Create the experience table
    experience_table = Table(experience_data, colWidths=[0.4 * (A4[0] - 80), 0.35 * (A4[0] - 80), 0.25 * (A4[0] - 80)])
    experience_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), style["accent"]),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.lightgrey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 1), (-1, -1), style["font"]),
        ("FONTSIZE", (0, 1), (-1, -1), 9.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("ALIGN", (1, 0), (-1, -1), "LEFT"),  # Left align for company and role
        ("WORDSPACE", (0, 0), (-1, -1), 2),  # Word space for readability
        ("WRAP", (0, 0), (-1, -1)),  # Enable wrapping
        ("KEEPTOGETHER", (0, 0), (-1, -1), 0),  # Disable KeepTogether for better pagination
    ]))

    story.append(experience_table)
    story.append(Spacer(1, 10))

    # Add the experience responsibilities under the table
    for exp in resume.experience:
        if exp.responsibilities:
            story.append(Paragraph(f"Responsibilities for {exp.role} at {exp.company}", st_section))
            responsibilities = [b.strip("•-\u2022\t ") for b in exp.responsibilities.splitlines() if b.strip()]
            if responsibilities:
                story.append(ListFlowable(
                    [
                        ListItem(Paragraph(
                            html.escape(markdown_to_html_bold(line), quote=False)
                                .replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>"),
                            st_bullet
                        )) for line in responsibilities
                    ],
                    bulletType="bullet",
                    bulletFontName="Helvetica",
                    bulletFontSize=8.5,
                    leftIndent=10,
                    bulletIndent=0
                ))
            story.append(Spacer(1, 10))

    _add_education(story, resume, st_section, st_p)
    _add_skills(story, resume, st_section, st_p)

    doc.build(story)
    buffer.seek(0)
    return buffer

def _template_8_compact_one_page(resume: Resume, style) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=30, leftMargin=30, topMargin=40, bottomMargin=35)

    st_name = ParagraphStyle("name_c", fontName=style["font"], fontSize=18, leading=22, spaceAfter=6, textColor=style["accent"])
    st_title = ParagraphStyle("title_c", fontName="Helvetica-Oblique", fontSize=10.8, leading=13, spaceAfter=6)
    st_p = ParagraphStyle("p_c", fontName=style["font"], fontSize=9.6, leading=12)
    st_section = ParagraphStyle("h2_c", fontName="Helvetica-Bold", fontSize=12.2, leading=14, spaceBefore=8, spaceAfter=5, textColor=style["accent"])
    st_bullet = ParagraphStyle("bullet_c", fontName=style["font"], fontSize=9.6, leading=12, leftIndent=14)

    story = []
    _build_header(story, resume, st_name, st_title, st_p, style)

    # summary shorter
    if resume.profile_summary:
        story.append(Paragraph("Summary", st_section))
        lines = [ln.strip() for ln in (resume.profile_summary or "").splitlines() if ln.strip()]
        story.append(Paragraph(_as_markdown_html("\n".join(lines[:3]), with_breaks=True), st_p))

    _add_experience(story, resume, st_section, st_p, st_bullet)

    # Skills in 3 columns (table)
    if resume.skills:
        story.append(Paragraph("Skills", st_section))
        tokens = []
        for ln in (resume.skills or "").splitlines():
            for part in re.split(r"[,\u2022•|/]", ln):
                t = part.strip()
                if t:
                    tokens.append(t)

        tokens = tokens[:60]
        # Fill by columns
        cols = 3
        rows = (len(tokens) + cols - 1) // cols
        grid = [["" for _ in range(cols)] for _ in range(rows)]
        for i, t in enumerate(tokens):
            r = i % rows
            c = i // rows
            if c < cols:
                grid[r][c] = t

        t = Table(grid, colWidths=[(A4[0] - 60) / 3] * 3)
        t.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("FONTNAME", (0, 0), (-1, -1), style["font"]),
            ("FONTSIZE", (0, 0), (-1, -1), 9.2),
            ("LEFTPADDING", (0, 0), (-1, -1), 2),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 1),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
        ]))
        story.append(t)

    _add_education(story, resume, st_section, st_p)

    doc.build(story)
    buffer.seek(0)
    return buffer


def _template_9_modern_cards(resume: Resume, style, st_name, st_title, st_p, st_section, st_bullet) -> BytesIO:
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, rightMargin=40, leftMargin=40, topMargin=50, bottomMargin=50)
    story = []

    _build_header(story, resume, st_name, st_title, st_p, style)
    _add_summary(story, resume, st_section, st_p)

    story.append(Paragraph("Experience", st_section))

    # Create table data for experience (including start and end dates)
    experience_data = [["Role", "Company", "Date"]]

    for exp in resume.experience:
        # Wrap the date range to avoid overflow
        wrapped_date = wrap_text(f"{exp.from_date} - {exp.to_date}", 25)  # Wrap date to 25 characters max

        experience_data.append([exp.role, exp.company, wrapped_date])

    # Create the experience table
    experience_table = Table(experience_data, colWidths=[0.4 * (A4[0] - 80), 0.35 * (A4[0] - 80), 0.25 * (A4[0] - 80)])
    experience_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), style["accent"]),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("GRID", (0, 0), (-1, -1), 0.6, colors.lightgrey),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("FONTNAME", (0, 1), (-1, -1), style["font"]),
        ("FONTSIZE", (0, 1), (-1, -1), 9.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 8),
        ("RIGHTPADDING", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("ALIGN", (1, 0), (-1, -1), "LEFT"),  # Left align for company and role
        ("WORDSPACE", (0, 0), (-1, -1), 2),  # Word space for readability
        ("WRAP", (0, 0), (-1, -1)),  # Enable wrapping
        ("KEEPTOGETHER", (0, 0), (-1, -1), 0),  # Disable KeepTogether for better pagination
    ]))

    story.append(experience_table)
    story.append(Spacer(1, 10))

    # Add the experience responsibilities under the table
    for exp in resume.experience:
        if exp.responsibilities:
            story.append(Paragraph(f"Responsibilities for {exp.role} at {exp.company}", st_section))
            responsibilities = [b.strip("•-\u2022\t ") for b in exp.responsibilities.splitlines() if b.strip()]
            if responsibilities:
                story.append(ListFlowable(
                    [
                        ListItem(Paragraph(
                            html.escape(markdown_to_html_bold(line), quote=False)
                                .replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>"),
                            st_bullet
                        )) for line in responsibilities
                    ],
                    bulletType="bullet",
                    bulletFontName="Helvetica",
                    bulletFontSize=8.5,
                    leftIndent=10,
                    bulletIndent=0
                ))
            story.append(Spacer(1, 10))

    _add_education(story, resume, st_section, st_p)
    _add_skills(story, resume, st_section, st_p)

    doc.build(story)
    buffer.seek(0)
    return buffer


def _template_10_hybrid_sidebar_highlights(resume: Resume, style, st_name, st_title, st_p, st_section, st_bullet) -> BytesIO:
    buffer = BytesIO()

    doc = BaseDocTemplate(buffer, pagesize=A4, leftMargin=30, rightMargin=30, topMargin=40, bottomMargin=40)
    page_w, page_h = A4

    gutter = 10
    sidebar_w = 0.28 * (page_w - doc.leftMargin - doc.rightMargin)
    main_w = (page_w - doc.leftMargin - doc.rightMargin) - sidebar_w - gutter

    sidebar = Frame(doc.leftMargin, doc.bottomMargin, sidebar_w, page_h - doc.topMargin - doc.bottomMargin, id="sidebar")
    main = Frame(doc.leftMargin + sidebar_w + gutter, doc.bottomMargin, main_w, page_h - doc.topMargin - doc.bottomMargin, id="main")
    full = Frame(doc.leftMargin, doc.bottomMargin, page_w - doc.leftMargin - doc.rightMargin, page_h - doc.topMargin - doc.bottomMargin, id="full")
    # First page: Two-column layout
    tpl_first = PageTemplate(id="two_col_first", frames=[sidebar, main], autoNextPageTemplate="single_col")

    # Subsequent pages: Single-column layout
    tpl_next = PageTemplate(id="single_col", frames=[full])

    doc.addPageTemplates([tpl_first, tpl_next])

    sb_h = ParagraphStyle("hy_sb_h", fontName="Helvetica-Bold", fontSize=11.5, leading=13.5, textColor=style["accent"], spaceAfter=6)
    sb_p = ParagraphStyle("hy_sb_p", fontName=style["font"], fontSize=9.8, leading=12)

    # Sidebar content
    s_story = []
    s_story.append(Paragraph(html.escape(resume.name or ""), ParagraphStyle("hy_name", fontName="Helvetica-Bold", fontSize=13.5, leading=16, textColor=style["accent"])))
    if resume.role_name:
        s_story.append(Paragraph(html.escape(resume.role_name), ParagraphStyle("hy_role", fontName="Helvetica-Oblique", fontSize=10, leading=12)))
    s_story.append(Spacer(1, 10))

    s_story.append(Paragraph("Contact", sb_h))
    for line in [resume.email, resume.phone, resume.address]:
        if line:
            s_story.append(Paragraph(html.escape(line), sb_p))
    if resume.linkedin:
        s_story.append(Paragraph(f"<a href='{html.escape(resume.linkedin)}'>{html.escape(resume.linkedin)}</a>", sb_p))
    s_story.append(Spacer(1, 12))

    if resume.skills:
        s_story.append(Paragraph("Keywords", sb_h))
        tokens = []
        for ln in (resume.skills or "").splitlines():
            for part in re.split(r"[,\u2022•|/]", ln):
                t = part.strip()
                if t:
                    tokens.append(t)
        for t in tokens[:30]:
            s_story.append(Paragraph(html.escape(t), sb_p))

    # Main content (Highlights + rest)
    m_story = []
    m_story.append(Paragraph("Highlights", st_section))

    # Derive 4 highlights from first bullets across experience + first summary line
    highlights = []
    if resume.profile_summary:
        first = (resume.profile_summary or "").split('.')[0].strip()
        if first:
            highlights.append(first)

    for exp in resume.experience or []:
        for b in _bullets_from_responsibilities(exp.responsibilities)[:2]:
            if len(highlights) >= 4:
                break
            highlights.append(b)
        if len(highlights) >= 4:
            break

    # Highlight tiles (2x2)
    tiles = []
    for h in highlights[:4]:
        tiles.append(Table(
            [[Paragraph(_as_markdown_html(h, with_breaks=False), ParagraphStyle("hi_p", fontName=style["font"], fontSize=9.6, leading=12))]],
            colWidths=[(main_w - 10) / 2]
        ))

    # style tiles
    for t in tiles:
        t.setStyle(TableStyle([
            ("BOX", (0, 0), (-1, -1), 0.7, style["accent"]),
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fbfbfd")),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]))

    grid = []
    for i in range(0, len(tiles), 2):
        row = tiles[i:i + 2]
        if len(row) == 1:
            row.append("")
        grid.append(row)

    hi_table = Table(grid, colWidths=[(main_w - 10) / 2, (main_w - 10) / 2])
    hi_table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
    ]))
    m_story.append(hi_table)
    m_story.append(Spacer(1, 8))

    _add_summary(m_story, resume, st_section, st_p)
    _add_experience(m_story, resume, st_section, st_p, st_bullet)
    _add_education(m_story, resume, st_section, st_p)

    story = s_story + [FrameBreak()] + m_story
    doc.build(story)
    buffer.seek(0)
    return buffer

@router.post("/pdf")
def generate_resume_pdfnew(
    resume: Resume,
    template_id: int = 4,
    randomize: bool = True
):
    """Generate resume PDF in one of 10 layouts (very different formats)."""
    if randomize:
        template_id = random.randint(1, 7)

    style_id = random.randint(1, 7)
    style = apply_style_variant(style_id)

    # --- Styles using built-in fonts (same style pattern you use) ---
    st_name = ParagraphStyle(
        "name",
        fontName=style["font"],
        fontSize=20,
        leading=24,
        spaceAfter=8,
        textColor=style["accent"]
    )
    st_title = ParagraphStyle("title", fontName="Helvetica-Oblique", fontSize=11.5, leading=14, spaceAfter=10)
    st_p = ParagraphStyle("p", fontName=style["font"], fontSize=10.5, leading=14)
    st_section = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=13.5, leading=16, spaceBefore=12, spaceAfter=6, textColor=style["accent"])
    st_bullet = ParagraphStyle("bullet", fontName=style["font"], fontSize=10.5, leading=14, leftIndent=14)

    # --- Render template ---
    if template_id == 1:
        buffer = _template_1_classic(resume, style, st_name, st_title, st_p, st_section, st_bullet)
    elif template_id == 2:
        buffer = _template_2_sidebar_two_column(resume, style, st_name, st_title, st_p, st_section, st_bullet)
    elif template_id == 3:
        buffer = _template_3_header_band_blocks(resume, style, st_name, st_title, st_p, st_section, st_bullet)
    elif template_id == 7:
        buffer = _template_4_executive_minimal(resume, style)
    elif template_id == 5:
        buffer = _template_7_timeline(resume, style, st_name, st_title, st_p, st_section, st_bullet)
    elif template_id == 6:
        buffer = _template_9_modern_cards(resume, style, st_name, st_title, st_p, st_section, st_bullet)
    elif template_id == 4:
        buffer = _template_10_hybrid_sidebar_highlights(resume, style, st_name, st_title, st_p, st_section, st_bullet)

    filename = f"{(resume.name or 'resume').replace(' ', '_')}_template_{template_id}.pdf"
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@router.post("/pdfold")
def generate_resume_pdf(resume: Resume):
    """Generate a professional resume PDF with bullet points for responsibilities."""
    style_id = random.randint(1, 7)
    style = apply_style_variant(style_id)

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        rightMargin=40, leftMargin=40, topMargin=50, bottomMargin=50
    )

    # --- Styles using built-in fonts ---
    st_name = ParagraphStyle(
        "name",
        fontName=style["font"],
        fontSize=20,
        leading=24,
        spaceAfter=8,
        textColor=style["accent"]
    )
    st_title = ParagraphStyle("title", fontName="Helvetica-Oblique", fontSize=11.5, leading=14, spaceAfter=10)
    st_p = ParagraphStyle("p", fontName=style["font"], fontSize=10.5, leading=14)
    st_section = ParagraphStyle("h2", fontName="Helvetica-Bold", fontSize=13.5, leading=16, spaceBefore=12, spaceAfter=6, textColor=style["accent"])
    st_bullet = ParagraphStyle("bullet", fontName=style["font"], fontSize=10.5, leading=14, leftIndent=14)

    story = []

    # --- Header ---
    story.append(Paragraph(html.escape(resume.name or ""), st_name))
    story.append(Spacer(1, 4))
    story.append(Paragraph(html.escape(resume.role_name or ""), st_title))
    contact = " | ".join(
        [x for x in [resume.email, resume.phone, resume.address] if x]
    )
    if contact:
        story.append(Paragraph(html.escape(contact), st_p))
    if resume.linkedin:
        story.append(Paragraph(f"<a href='{html.escape(resume.linkedin)}'>{html.escape(resume.linkedin)}</a>", st_p))
    story.append(Spacer(1, 10))
    # story.append(HRFlowable(width="100%", color=colors.black, thickness=0.6, spaceBefore=6, spaceAfter=10))
    story.append(HRFlowable(
        width="100%",
        color=style["accent"],
        thickness=style["line_thickness"],
        spaceBefore=6,
        spaceAfter=10
    ))

    # --- Profile Summary ---
    if resume.profile_summary:
        story.append(Paragraph("Profile Summary", st_section))
        # story.append(Paragraph(html.escape(resume.profile_summary).replace("\n", "<br/>"), st_p))
        summary_text = markdown_to_html_bold(resume.profile_summary)
        summary_text = html.escape(summary_text, quote=False).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")
        summary_text = summary_text.replace("\n", "<br/>")
        story.append(Paragraph(summary_text, st_p))

    # --- Education ---
    if resume.education:
        story.append(Paragraph("Education", st_section))
        for edu in resume.education:
            text = (
                f"<b>{html.escape(edu.degree)}</b> in <b>{html.escape(edu.category)}</b> — {html.escape(edu.university)} "
                f"({html.escape(edu.from_year)}–{html.escape(edu.to_year)})"
                f"<br/>{html.escape(edu.location)}"
            )
            story.append(Paragraph(text, st_p))
            story.append(Spacer(1, 4))

    # --- Experience ---
    if resume.experience:
        story.append(Paragraph("Professional Experience", st_section))
        for exp in resume.experience:
            story.append(Paragraph(
                f"<b>{html.escape(exp.role)}</b> — {html.escape(exp.company)} "
                f"({html.escape(exp.from_date)}–{html.escape(exp.to_date)})", st_p))
            if exp.location:
                story.append(Paragraph(html.escape(exp.location), st_p))
            story.append(Spacer(1, 4))

            # --- Responsibilities with bullet points ---
            bullets = [
                b.strip("•-\u2022\t ") for b in (exp.responsibilities or "").splitlines() if b.strip()
            ]
            if bullets:
                story.append(ListFlowable(
                    # [ListItem(Paragraph(html.escape(line), st_bullet)) for line in bullets],
                    [ListItem(Paragraph(
                        html.escape(markdown_to_html_bold(line), quote=False)
                            .replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>"),
                        st_bullet
                    )) for line in bullets],
                    bulletType="bullet",
                    bulletFontName="Helvetica",
                    bulletFontSize=8.5,
                    leftIndent=10,
                    bulletIndent=0
                ))
            story.append(Spacer(1, 8))

    # --- Skills ---
    if resume.skills:
        story.append(Paragraph("Skills", st_section))
        # story.append(Paragraph(html.escape(resume.skills).replace("\n", "<br/>"), st_p))
        skills_text = markdown_to_html_bold(resume.skills)
        skills_text = html.escape(skills_text, quote=False).replace("&lt;b&gt;", "<b>").replace("&lt;/b&gt;", "</b>")
        skills_text = skills_text.replace("\n", "<br/>")
        story.append(Paragraph(skills_text, st_p))

    doc.build(story)
    buffer.seek(0)

    filename = f"{(resume.name or 'resume').replace(' ', '_')}_resume.pdf"
    return StreamingResponse(
        buffer,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

@router.get("/counts/range")
def get_counts_range(from_date: str, to_date: str):
    """
    Return SUM of customization counts between two dates (inclusive).
    Always include all resumes, even those with 0.
    """
    counts_dir = "data/counts"
    os.makedirs(counts_dir, exist_ok=True)

    # --- Validate dates ---
    CET = pytz.timezone("Europe/Paris")

    try:
        start = datetime.strptime(from_date, "%Y-%m-%d").replace(tzinfo=CET)
        end = datetime.strptime(to_date, "%Y-%m-%d").replace(tzinfo=CET)
    except Exception:
        return {"error": "❌ Invalid date format. Use YYYY-MM-DD"}

    if start > end:
        return {"error": "❌ from_date cannot be greater than to_date"}

    # ---------- 1️⃣ Load ALL resume names ----------
    resumes_path = os.getenv("RESUME_PATH", "data/resumes")
    os.makedirs(resumes_path, exist_ok=True)
    files = [
        f for f in os.listdir(resumes_path)
        if f.startswith("resume_") and f.endswith(".json")
    ]

    all_resumes = [
        f.replace("resume_", "").replace(".json", "").replace("_", " ").lower()
        for f in files
    ]

    # Create default counts = 0
    merged_counts = {name.replace(" ", "_"): 0 for name in all_resumes}

    # ---------- 2️⃣ Load every daily count file ----------
    current = start
    extra_found_keys = set()

    while current <= end:
        fname = f"{counts_dir}/{current.strftime('%Y-%m-%d')}.json"
        if os.path.exists(fname):
            with open(fname, "r", encoding="utf-8") as f:
                daily_counts = json.load(f)

            for key, value in daily_counts.items():
                merged_counts[key] = merged_counts.get(key, 0) + value
                extra_found_keys.add(key)

        current += timedelta(days=1)

    # ---------- 3️⃣ Add counts for resumes NOT in filesystem anymore ----------
    for lost_key in extra_found_keys:
        if lost_key not in merged_counts:
            merged_counts[lost_key] = daily_counts.get(lost_key, 0)

    return {
        "from": from_date,
        "to": to_date,
        "counts": merged_counts,
        "total": sum(merged_counts.values()),
        "resumes": list(merged_counts.keys()),
    }

@router.get("/counts/{date}")
def get_counts(date: str):
    """
    Return customization counts for a given date (YYYY-MM-DD).
    Always include all resumes, even those with 0 counts.
    """
    counts_dir = "data/counts"
    os.makedirs(counts_dir, exist_ok=True)
    path = os.path.join(counts_dir, f"{date}.json")

    # Load existing counts
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            counts = json.load(f)
    else:
        counts = {}

    # ✅ Get all resume names from saved resumes
    resumes_path = os.getenv("RESUME_PATH", "data/resumes")
    os.makedirs(resumes_path, exist_ok=True)
    files = [f for f in os.listdir(resumes_path) if f.startswith("resume_") and f.endswith(".json")]
    all_resumes = [
        f.replace("resume_", "").replace(".json", "").replace("_", " ").lower()
        for f in files
    ]

    # ✅ Merge counts (include 0 for missing)
    merged_counts = {}
    for name in all_resumes:
        key = name.replace(" ", "_")
        merged_counts[key] = counts.get(key, 0)

    # ✅ Also keep any extra names in counts (if resume file was deleted)
    for key, value in counts.items():
        if key not in merged_counts:
            merged_counts[key] = value

    return {
        "date": date,
        "counts": merged_counts,
        "total": sum(merged_counts.values()),
        "resumes": list(merged_counts.keys()),
    }
