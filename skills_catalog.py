"""Agent Skills for the health coach (Agent Skills open format, loaded with ADK's SkillToolset).

Single source of truth: the same dictionaries build the ADK skills, the UI cards, and the
downloadable SKILL.md files. Health content is general demo guidance, not a clinical protocol.
"""
import json

SKILLS = [
    {
        "name": "vitals-interpretation",
        "agents": ["vitals_agent"],
        "description": ("Explains blood pressure, glucose and weight readings in plain language using general "
                        "reference ranges. Use when the user asks what a reading means, whether it is good or "
                        "high, or wants help understanding a trend."),
        "instructions": (
            "# Vitals interpretation\n"
            "Use only when the user asks what a reading means. Do not use it for plain logging.\n\n"
            "1. Read `references/ranges.md` for the general reference ranges.\n"
            "2. Compare the reading with the ranges and name the category in plain words.\n"
            "3. Say this is general information, not a diagnosis, and that the care team sets personal targets.\n"
            "4. If a tool returned a safety_alert, also follow the escalation-protocol skill.\n"
            "5. Keep the answer to two short spoken sentences.\n"
        ),
        "references": {
            "ranges.md": (
                "# General adult reference ranges (demo guidance, not a clinical protocol)\n\n"
                "Blood pressure (mmHg):\n"
                "- Normal: under 120 and under 80\n"
                "- Elevated: 120-129 and under 80\n"
                "- Stage 1 high: 130-139 or 80-89\n"
                "- Stage 2 high: 140 or more, or 90 or more\n"
                "- Urgent: above 180 and/or above 120. Contact a doctor today. With chest pain, severe headache, "
                "confusion or trouble speaking, call emergency services.\n\n"
                "Fasting glucose (mg/dL) for people without diabetes:\n"
                "- Normal 70-99, prediabetes range 100-125, diabetes range 126 or more (needs clinician confirmation)\n"
                "- People living with diabetes often have fasting targets of 80-130 and under 180 two hours after "
                "a meal, but the care team sets the personal target\n"
                "- Below 70 is low: follow the care team's low-sugar plan\n\n"
                "Weight: describe the change in kg over the period. Do not judge body size or set a target weight.\n"
            ),
        },
    },
    {
        "name": "diabetes-friendly-meals",
        "agents": ["nutrition_agent"],
        "description": ("Guidance for diabetes-friendly, vegetarian-friendly Indian meal ideas that respects the app's "
                        "safe food list. Use when the user asks what to eat, wants a meal idea, or asks to swap a food."),
        "instructions": (
            "# Diabetes-friendly meals\n"
            "1. Call `suggest_foods` first. Never suggest a food that is blocked by an allergy or diet rule.\n"
            "2. Read `references/meal-patterns.md`.\n"
            "3. Offer one or two options from the safe list and add one simple pairing or portion tip.\n"
            "4. Never promise a blood sugar result.\n"
            "5. If the user wants a blocked food, say why in one sentence and offer a safe swap.\n"
        ),
        "references": {
            "meal-patterns.md": (
                "# Meal patterns (general guidance)\n\n"
                "- Plate idea: half non-starchy vegetables, a quarter protein (dal, paneer, sprouts, yogurt), "
                "a quarter whole grains.\n"
                "- Prefer whole grains and legumes over refined grains and sweets.\n"
                "- Eat at regular times and watch portion size.\n"
                "- Swap ideas: plain rice -> moong dal khichdi with vegetables; sweet snack -> sprouts salad.\n"
                "- Portions and carbohydrate targets depend on the person's care plan.\n"
            ),
        },
    },
    {
        "name": "sleep-and-activity-coaching",
        "agents": ["lifestyle_agent"],
        "description": ("Gives short, practical coaching on sleep and exercise. Use when the user asks how to sleep "
                        "better, whether they exercise enough, or wants a simple plan."),
        "instructions": (
            "# Sleep and activity coaching\n"
            "1. Read `references/sleep-activity.md`.\n"
            "2. Compare what the user told you with the guidance.\n"
            "3. Give exactly one specific, small tip.\n"
            "4. Suggest seeing a doctor for long-lasting sleep problems or any chest symptoms during exercise.\n"
        ),
        "references": {
            "sleep-activity.md": (
                "# Sleep and activity (general adult guidance)\n\n"
                "- Sleep: aim for 7 or more hours a night on a steady schedule. Dim screens 30-60 minutes before "
                "bed and avoid caffeine late in the day.\n"
                "- Activity: about 150 minutes a week of moderate activity such as brisk walking, plus muscle "
                "strengthening on 2 days.\n"
                "- Start small and add 5-10 minutes a week.\n"
                "- Stop and seek care for chest pain, dizziness or severe breathlessness.\n"
            ),
        },
    },
    {
        "name": "daily-checkin-summary",
        "agents": ["coach"],
        "description": ("Writes a short end-of-day recap from saved records and says what is still missing. Use when "
                        "the user asks for a summary, a recap, or how they are doing today."),
        "instructions": (
            "# Daily check-in summary\n"
            "1. Call `get_history_summary` with days=1.\n"
            "2. Mention any flagged reading first.\n"
            "3. Say in one sentence what was logged today.\n"
            "4. Name up to three items still missing from: meal, medication, blood pressure, glucose, sleep, "
            "workout, stress, weight.\n"
            "5. End with one specific, encouraging suggestion. Use at most three spoken sentences.\n"
        ),
        "references": {},
    },
    {
        "name": "escalation-protocol",
        "agents": ["coach", "vitals_agent", "wellbeing_agent"],
        "description": ("Standard wording for safety alerts, urgent readings and referrals to a doctor or emergency "
                        "services. Use when a tool returns a safety_alert, the user mentions worrying symptoms, or "
                        "asks for a diagnosis or a dose change."),
        "instructions": (
            "# Escalation protocol\n"
            "1. Say the safety alert first, clearly and calmly.\n"
            "2. Read `references/wording.md` and use the matching wording.\n"
            "3. Never diagnose and never change a dose. Refer to a doctor or pharmacist.\n"
            "4. Do not log anything a tool blocked.\n"
            "5. Keep it short, in plain words, without jargon.\n"
        ),
        "references": {
            "wording.md": (
                "# Wording\n\n"
                "- Emergency symptoms (chest pain, trouble breathing, fainting, signs of stroke): tell the user to call "
                "emergency services now (112 in India) and not to wait.\n"
                "- Very high or very low reading without symptoms: suggest contacting their doctor today and "
                "rechecking after resting for a few minutes.\n"
                "- Dose or diagnosis questions: explain that a doctor or pharmacist must answer this.\n"
                "- High stress or low mood: acknowledge it kindly and suggest talking to someone they trust or a "
                "mental health professional.\n"
            ),
        },
    },
    {
        "name": "memory-recall",
        "agents": ["coach"],
        "description": ("Answers questions about the patient's last 10 days of history such as trends, averages and "
                        "comparisons. Use when the user asks about last week, earlier readings, progress, or whether "
                        "things are improving."),
        "instructions": (
            "# Memory recall\n"
            "1. Call `get_history_summary` with the number of days (maximum 10) and the record type if one is named.\n"
            "2. State the window and how many entries exist.\n"
            "3. Compare the first and last values and the average. Say up, down or steady, with the numbers.\n"
            "4. Do not claim causes.\n"
            "5. If nothing is saved in the window, say so and suggest logging something.\n"
            "6. Use at most three spoken sentences.\n"
        ),
        "references": {},
    },
]

BY_NAME = {s["name"]: s for s in SKILLS}


def skills_for(agent_name: str) -> list:
    return [s for s in SKILLS if agent_name in s["agents"]]


def adk_available() -> bool:
    try:
        from google.adk.skills import load_skill_from_dir, models  # noqa: F401
        from google.adk.tools import skill_toolset  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


def adk_skills_for(agent_name: str) -> list:
    from google.adk.skills import models

    out = []
    for s in skills_for(agent_name):
        out.append(models.Skill(
            frontmatter=models.Frontmatter(name=s["name"], description=s["description"]),
            instructions=s["instructions"],
            resources=models.Resources(references=dict(s["references"])),
        ))
    return out


def skill_md(s: dict) -> str:
    """Portable SKILL.md text (Agent Skills format)."""
    return f"---\nname: {s['name']}\ndescription: {json.dumps(s['description'])}\n---\n\n{s['instructions']}"
