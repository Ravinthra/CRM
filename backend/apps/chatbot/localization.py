"""Localized chatbot prompts and replies for English (en), Tamil (ta), and Hindi (hi)."""

from __future__ import annotations

TRANSLATIONS: dict[str, dict[str, str]] = {
    "en": {
        "greeting": (
            "Welcome to {company_name} Recruitment Assistant! I can help you apply, complete your "
            "profile, check application status, request an interview slot, "
            "or connect to a recruiter."
        ),
        "ask_identity": (
            "Please share your Full Name, Email, and 10-digit Indian Mobile (+91) along with DPDP "
            "consent (e.g. 'Ananya Synth, ananya@example.test, 9876543210, yes')."
        ),
        "consent_required": (
            "DPDP Act 2023 data processing consent is mandatory before saving your profile. "
            "Please confirm consent to continue."
        ),
        "ask_education": "What is your highest education qualification and college/university?",
        "ask_experience": "How many years of total work experience do you have? (e.g. '4 years' or '0' for fresher)",  # noqa: E501
        "ask_role": "What is your current or target job role? (e.g. Backend Python Engineer)",
        "ask_skills": "List your key technical or functional skills separated by commas (e.g. Python, Django, MySQL, React).",  # noqa: E501
        "ask_projects": "Briefly describe your top project or achievement.",
        "ask_expected_salary": "What is your expected annual CTC in INR? (e.g. '1200000' or '12 LPA')",  # noqa: E501
        "ask_notice_period": "What is your notice period in days? (e.g. 'Immediate', '30 days', or '60')",  # noqa: E501
        "ask_availability": "What is your preferred availability for tests/interviews? (e.g. 'Weekdays 10 AM - 5 PM IST')",  # noqa: E501
        "ask_cv": (
            "Final step: please upload your CV (.pdf, .docx, .doc) using the attachment icon, "
            "or reply 'skip' to submit your chatbot profile directly."
        ),
        "completed": (
            "Thank you, {full_name}! Your profile and application for {job_title} are saved. "
            "Status: {status}."
        ),
        "completed_screened": (
            "Thank you, {full_name}! Your profile is saved and AI screening scored {score}% "
            "({outcome}). Reason: {reason}"
        ),
        "status_found": "Latest application status for {job_title}: {status} (Source: {source}).",
        "status_not_found": (
            "No applications matched your verified email/mobile in {company_name} yet. "
            "Reply 'apply' to start an application."
        ),
        "status_need_verify": (
            "To verify your identity and protect your privacy, please sign in to the Candidate "
            "Portal with your password or passkey before checking application status."
        ),
        "slot_confirmed": (
            "Preferred interview slot saved: '{slot}'. Calendar auto-booking activates in Round 1 "
            "scheduling after screening/aptitude."
        ),
        "handoff_done": (
            "Your conversation has been escalated to a {company_name} recruiter. "
            "A team member will follow up shortly."
        ),
        "language_changed": "Language switched to English. How can I assist you next?",
    },
    "ta": {
        "greeting": (
            "{company_name} வேலைவாய்ப்பு உதவியாளருக்கு வரவேற்கிறோம்! விண்ணப்பிக்க, சுயவிவரத்தை "
            "பூர்த்தி செய்ய, விண்ணப்ப நிலையை அறிய, நேரத்தை தேர்வு செய்ய அல்லது ஆட்சேர்ப்பு "
            "அதிகாரியுடன் பேச நான் உதவுவேன்."
        ),
        "ask_identity": (
            "உங்கள் முழு பெயர், மின்னஞ்சல், +91 கைபேசி எண் மற்றும் DPDP சம்மதத்தை பகிரவும் "
            "(உதாரணம்: 'Ananya, ananya@example.test, 9876543210, yes')."
        ),
        "consent_required": (
            "DPDP Act 2023 தரவு செயலாக்க சம்மதம் கட்டாயமானது. தொடர சம்மதம் அளிக்கவும்."
        ),
        "ask_education": "உங்கள் உயர்ந்த கல்வித் தகுதி (Education) என்ன?",
        "ask_experience": "உங்களுக்கு எத்தனை ஆண்டுகள் பணி அனுபவம் (Experience) உள்ளது? (உதாரணம்: 4 years)",  # noqa: E501
        "ask_role": "உங்கள் தற்போதைய அல்லது விரும்பும் பணிப் பொறுப்பு (Role) என்ன?",
        "ask_skills": "உங்கள் முக்கிய திறன்களை (Skills) கமா மூலம் பிரித்து எழுதவும் (உதாரணம்: Python, Django, MySQL).",  # noqa: E501
        "ask_projects": "நீங்கள் செய்த முக்கிய திட்டத்தை (Project) சுருக்கமாக கூறவும்.",
        "ask_expected_salary": "உங்கள் எதிர்பார்க்கப்படும் ஆண்டு ஊதியம் (Expected Annual INR CTC) எவ்வளவு? (உதாரணம்: 1200000 அல்லது 12 LPA)",  # noqa: E501
        "ask_notice_period": "உங்கள் நோட்டீஸ் காலம் (Notice Period) எத்தனை நாட்கள்? (உதாரணம்: 30 days)",  # noqa: E501
        "ask_availability": "தேர்வு மற்றும் நேர்காணலுக்கான உங்கள் வசதியான நேரம் (Availability) என்ன?",
        "ask_cv": (
            "இறுதி படி: உங்கள் சுயவிவரக் குறிப்பை (.pdf / .docx CV) பதிவேற்றவும் அல்லது "
            "தொடர 'skip' என அனுப்பவும்."
        ),
        "completed": (
            "நன்றி, {full_name}! {job_title} பணிக்கான உங்கள் விவரங்கள் சேமிக்கப்பட்டன. நிலை: {status}."
        ),
        "completed_screened": (
            "நன்றி, {full_name}! உங்கள் சுயவிவரம் சேமிக்கப்பட்டு AI மதிப்பெண் {score}% ({outcome}) "
            "கணக்கிடப்பட்டது."
        ),
        "status_found": "{job_title} பணிக்கான உங்கள் தற்போதைய நிலை: {status}.",
        "status_not_found": "{company_name}-ல் உங்கள் விண்ணப்பம் இன்னும் பதிவாகவில்லை.",
        "status_need_verify": (
            "உங்கள் தனியுரிமையைப் பாதுகாக்க, விண்ணப்ப நிலையை அறிய Candidate Portal-இல் "
            "கடவுச்சொல் (Password) அல்லது Passkey மூலம் உள்நுழையவும்."
        ),
        "slot_confirmed": "நேர்காணலுக்கான விருப்ப நேரம் பதிவு செய்யப்பட்டது: '{slot}'.",
        "handoff_done": "உங்கள் கோரிக்கை {company_name} ஆட்சேர்ப்பு அதிகாரிக்கு அனுப்பப்பட்டது.",
        "language_changed": "மொழி தமிழுக்கு மாற்றப்பட்டது. தொடர்ந்து விவரங்களை வழங்கவும்.",
    },
    "hi": {
        "greeting": (
            "{company_name} भर्ती सहायक में आपका स्वागत है! मैं आवेदन करने, प्रोफ़ाइल पूरा करने, "
            "आवेदन स्थिति जानने, स्लॉट चुनने या रिक्रूटर से जुड़ने में आपकी मदद कर सकता हूँ।"
        ),
        "ask_identity": (
            "कृपया अपना पूरा नाम, ईमेल, +91 मोबाइल नंबर और DPDP सहमति साझा करें "
            "(उदाहरण: 'Ananya, ananya@example.test, 9876543210, yes')."
        ),
        "consent_required": (
            "आगे बढ़ने के लिए DPDP Act 2023 डेटा सहमति आवश्यक है। कृपया सहमति पुष्टि करें।"
        ),
        "ask_education": "आपकी उच्चतम शैक्षणिक योग्यता (Education) क्या है?",
        "ask_experience": "आपके पास कुल कितने वर्षों का कार्य अनुभव (Experience) है? (जैसे: 4 years)",  # noqa: E501
        "ask_role": "आपकी वर्तमान या लक्षित भूमिका (Role) क्या है?",
        "ask_skills": "कृपया अपने मुख्य कौशल (Skills) कॉमा से अलग लिखें (जैसे: Python, Django, SQL)।",  # noqa: E501
        "ask_projects": "अपने एक प्रमुख प्रोजेक्ट (Project) का संक्षिप्त विवरण दें।",
        "ask_expected_salary": "आपका अपेक्षित वार्षिक वेतन (Expected Annual INR CTC) क्या है? (जैसे: 1200000 या 12 LPA)",  # noqa: E501
        "ask_notice_period": "आपका नोटिस पीरियड (Notice Period) कितने दिनों का है? (जैसे: 30 days)",
        "ask_availability": "टेस्ट और इंटरव्यू के लिए आपकी उपलब्धता (Availability) क्या है?",
        "ask_cv": (
            "अंतिम चरण: कृपया अपना CV (.pdf / .docx) अपलोड करें या सीधे सबमिट करने के लिए 'skip' लिखें।"  # noqa: E501
        ),
        "completed": (
            "धन्यवाद, {full_name}! {job_title} के लिए आपकी प्रोफ़ाइल और आवेदन सहेजा गया। स्थिति: {status}."
        ),
        "completed_screened": (
            "धन्यवाद, {full_name}! आपकी प्रोफ़ाइल सहेजी गई और AI स्कोर {score}% ({outcome}) रहा।"
        ),
        "status_found": "{job_title} के लिए आपका वर्तमान आवेदन स्टेटस: {status}।",
        "status_not_found": "{company_name} में आपका कोई आवेदन नहीं मिला।",
        "status_need_verify": (
            "अपनी गोपनीयता की रक्षा और पहचान सत्यापित करने के लिए, आवेदन स्थिति देखने से पहले कृपया "
            "Candidate Portal में पासवर्ड या Passkey से साइन इन करें।"
        ),
        "slot_confirmed": "पसंदीदा इंटरव्यू स्लॉट सहेजा गया: '{slot}'।",
        "handoff_done": "आपकी बातचीत {company_name} रिक्रूटर को सौंप दी गई है।",
        "language_changed": "भाषा हिंदी में बदल दी गई है। कृपया आगे जानकारी साझा करें।",
    },
}


def get_localized_text(language: str, key: str, **kwargs) -> str:
    lang = language if language in TRANSLATIONS else "en"
    template = TRANSLATIONS[lang].get(key) or TRANSLATIONS["en"].get(key, "")
    try:
        return template.format(**kwargs)
    except KeyError:
        return template
