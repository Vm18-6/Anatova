"""Choice menus for the OSCE stations: the learner picks what to ask, examine, say or do instead of typing it.

Each station gets `menu = {"groups": [...], "conclusion": [...]}` (joined onto `patient_state` in `app/seed/osce.py`).

* An option with `fact` reveals that authored fact (the patient's or examiner's answer is the authored line, so it needs no model and cannot leak).
* An option with `reply` (and no fact) is answered by that authored line. It is either neutral (`good` is absent, nothing is revealed) or a *distractor*:
  `bad: True` with `why` explaining, in the feedback at the end, what is wrong with it. A distractor is never counted when the station is marked.
* `conclusion` groups are chosen once at the end (`multi` = more than one allowed); the chosen texts become the written answer that the checklist's
  keywords look for. `good` marks the options a good candidate would choose; the others carry a `why`.

Every text here is English and is translated for the learner like all other study material. The words the checklist's keywords look for are in the texts.
"""

from __future__ import annotations


def Q(id_: str, text: str, fact: str) -> dict:  # noqa: N802 - short constructors keep the tables below readable
    """An option that reveals an authored fact."""
    return {"id": id_, "text": text, "fact": fact}


def S(id_: str, text: str, reply: str) -> dict:  # noqa: N802
    """A neutral or good statement answered by an authored line, revealing no fact (its words count for the keyword items)."""
    return {"id": id_, "text": text, "reply": reply}


def X(id_: str, text: str, reply: str, why: str) -> dict:  # noqa: N802
    """A distractor: answered in character, never counted, explained in the feedback."""
    return {"id": id_, "text": text, "reply": reply, "bad": True, "why": why}


def C(id_: str, text: str, good: bool = False, why: str = "") -> dict:  # noqa: N802
    """A conclusion option."""
    out = {"id": id_, "text": text, "good": good}
    if why:
        out["why"] = why
    return out


MENUS: dict[str, dict] = {
    # --------------------------------------------------------------------------------------------------------------------------- history
    "Chest tightness on exertion — focused history": {
        "groups": [
            {"title": "Opening", "options": [
                S("o1", "Hello, I'm Dr Ali. Can you confirm your name and date of birth, and is it okay if I ask you some questions?", "Yes, of course. Go ahead, doctor."),
                S("o2", "Tell me what has brought you in today, in your own words.", "It's this chest thing. It's been bothering me for a few weeks and my GP wanted it checked."),
            ]},
            {"title": "The chest pain", "options": [
                Q("p1", "Can you describe the pain? What is it like?", "f1"),
                Q("p2", "When did it start, and how has it changed since?", "f2"),
                Q("p3", "Does the pain spread anywhere, for example to your arm, jaw or neck?", "f3"),
                Q("p4", "How severe is it, out of ten?", "f4"),
                Q("p5", "What brings it on, what eases it, and does it come on at rest?", "f5"),
                Q("p6", "Do you get sweating, nausea, breathlessness or blackouts with it?", "f6"),
                Q("p7", "Any cough, fever, leg swelling, or pain when you breathe in or change position?", "f7"),
                X("p8", "Does the pain get worse when you press on your chest wall?", "No, pressing on it doesn't change anything.", "A reasonable question, but it is low yield compared with the questions that separate cardiac pain from the alternatives, and the minutes are limited."),
            ]},
            {"title": "Background", "options": [
                Q("b1", "Do you have any medical conditions, such as high blood pressure, high cholesterol or diabetes? Any operations?", "f8"),
                Q("b2", "What medicines do you take, and do you have any allergies?", "f9"),
                Q("b3", "Does heart disease run in your family?", "f10"),
                Q("b4", "Do you smoke or drink alcohol? What is your job?", "f11"),
                Q("b5", "What are you most worried about, and what were you hoping I could do for you today?", "f12"),
                X("b6", "Have you travelled abroad recently?", "No, I haven't been out of the country for years.", "Low yield here: there is no fever or infection feature, and the time is better spent on risk factors and the pain itself."),
                X("b7", "Do you support a football team?", "Er... what has that got to do with my chest?", "Not relevant to the problem. Each question should help you decide what is wrong or how dangerous it is."),
            ]},
            {"title": "Closing", "options": [
                S("c1", "To summarise what you have told me so far: have I got that right?", "Yes, that's right."),
                X("c2", "It's probably just a muscle strain, so there is nothing to worry about.", "Oh, that's a relief. But my dad... are you sure?", "False reassurance before the risk has been assessed. Exertional chest tightness can be a heart problem and reassurance may delay care."),
            ]},
        ],
        "conclusion": [
            {"id": "diagnosis", "label": "Your working diagnosis", "multi": False, "options": [
                C("d1", "Working diagnosis: acute coronary syndrome (unstable angina)", True),
                C("d2", "Working diagnosis: stable angina", False, "The pain has come on at rest and lasted twenty minutes: that is an acute coronary syndrome until proven otherwise, not stable angina."),
                C("d3", "Working diagnosis: musculoskeletal chest pain", False, "Pain that is exertional, central, spreads to the arm and jaw with sweating is cardiac until proven otherwise."),
                C("d4", "Working diagnosis: gastro-oesophageal reflux", False, "Reflux is a differential, but it must not be the working diagnosis while a cardiac cause is likely."),
                C("d5", "Working diagnosis: pulmonary embolism", False, "There is no pleuritic pain, cough or leg swelling: this is on the differential, not the leading diagnosis."),
            ]},
            {"id": "differential", "label": "Your differential diagnosis", "multi": True, "options": [
                C("e1", "Aortic dissection", True),
                C("e2", "Pulmonary embolism", True),
                C("e3", "Gastro-oesophageal reflux (GORD)", True),
                C("e4", "Musculoskeletal pain", True),
                C("e5", "Pericarditis", True),
                C("e6", "Acute appendicitis", False, "Not a cause of central chest pain on exertion."),
                C("e7", "Migraine", False, "Not a cause of this chest pain."),
            ]},
            {"id": "plan", "label": "Your immediate plan", "multi": True, "options": [
                C("m1", "Urgent 12-lead ECG and troponin", True),
                C("m2", "Escalate to the senior doctor and cardiology", True),
                C("m3", "Give aspirin 300 mg unless contraindicated", True),
                C("m4", "Discharge with advice and GP follow-up", False, "Rest pain lasting twenty minutes needs urgent assessment, not discharge."),
                C("m5", "Arrange an outpatient exercise test", False, "An exercise test is unsafe and too slow when an acute coronary syndrome is suspected."),
                C("m6", "Arrange a routine chest X-ray in six weeks", False, "Not an appropriate response to a possible acute coronary syndrome."),
            ]},
        ],
    },
    # --------------------------------------------------------------------------------------------------------------------------- examination
    "Abdominal examination": {
        "groups": [
            {"title": "Preparation", "options": [
                Q("a1", "Wash my hands", "x1"),
                Q("a2", "Introduce myself, explain the examination, gain consent, position the patient flat and expose her abdomen from the nipples to the knees", "x2"),
            ]},
            {"title": "Look", "options": [
                Q("l1", "Look at the patient from the end of the bed and take her observations: temperature, pulse and blood pressure", "x3"),
                Q("l2", "Inspect the abdomen for scars, distension, masses and movement with breathing", "x4"),
            ]},
            {"title": "Feel", "options": [
                Q("f1", "Palpate lightly in all regions, starting away from the pain and watching her face", "x5"),
                Q("f2", "Palpate deeply for masses", "x6"),
                Q("f3", "Check for peritonism: guarding and rebound tenderness", "x7"),
                Q("f4", "Elicit Rovsing's sign, the psoas sign and the obturator sign", "x8"),
                Q("f5", "Palpate for the liver, spleen, kidneys and aorta", "x9"),
                X("f6", "Press firmly over the most painful area first", "Examiner: The patient cries out and tightens her abdominal wall; she can no longer relax enough to be examined.", "Palpate lightly and start away from the pain, watching the face. Pressing on the painful area first causes guarding and spoils the rest of the examination."),
            ]},
            {"title": "Percuss, listen, complete", "options": [
                Q("p1", "Percuss the abdomen, including for ascites", "x10"),
                Q("p2", "Auscultate for bowel sounds", "x11"),
                Q("p3", "Examine the hernial orifices and the external genitalia", "x12"),
                Q("p4", "To complete: I would do urinalysis and a pregnancy test, and a pelvic or rectal examination if indicated", "x13"),
                X("p5", "Request an urgent CT scan before examining her", "Examiner: Please examine the patient first; a scan is not a substitute for examination.", "Examine and take a history first: the examination decides what imaging, if any, is needed."),
                X("p6", "Examine the chest and heart", "Examiner: The chest is clear and the heart sounds are normal. Please return to the abdomen.", "Low yield for a patient with 18 hours of abdominal pain: keep to the abdominal examination within the time."),
            ]},
        ],
        "conclusion": [
            {"id": "diagnosis", "label": "Your leading diagnosis", "multi": False, "options": [
                C("d1", "Leading diagnosis: acute appendicitis", True),
                C("d2", "Leading diagnosis: ectopic pregnancy", False, "Ectopic pregnancy must be excluded (pregnancy test), but the pain that began centrally and moved to the right iliac fossa with fever and guarding points to appendicitis."),
                C("d3", "Leading diagnosis: gastroenteritis", False, "There are no diarrhoea or vomiting features and she has peritonism: gastroenteritis does not explain it."),
                C("d4", "Leading diagnosis: urinary tract infection", False, "A urine infection would not cause rebound tenderness and guarding."),
            ]},
            {"id": "differential", "label": "Your differential diagnosis", "multi": True, "options": [
                C("e1", "Ectopic pregnancy", True),
                C("e2", "Ovarian pathology (torsion or cyst)", True),
                C("e3", "Pelvic inflammatory disease (PID)", True),
                C("e4", "Mesenteric adenitis", True),
                C("e5", "Crohn's disease", True),
                C("e6", "Acute cholecystitis", False, "Cholecystitis causes right upper quadrant pain, not right iliac fossa pain."),
                C("e7", "Peptic ulcer perforation", False, "Not consistent with the localised right iliac fossa findings."),
            ]},
        ],
    },
    # --------------------------------------------------------------------------------------------------------------------------- counselling
    "Explaining a new diagnosis of type 2 diabetes": {
        "groups": [
            {"title": "Opening", "options": [
                S("o1", "Hello Mrs Petrova, I'm Dr Ali. Can you confirm your name and date of birth? Is it okay if we go through your blood results together?", "Yes, that's fine. I've been a bit anxious since the receptionist called."),
            ]},
            {"title": "Find out", "options": [
                Q("k1", "What do you already know about diabetes, and what have you heard about your results?", "f1"),
                Q("k2", "How are you feeling about this? What worries you most?", "f2"),
                Q("k3", "Have you noticed being thirstier than usual, passing more urine or feeling tired?", "f5"),
                Q("k4", "Tell me about your usual eating, your exercise and your weight.", "f3"),
                Q("k5", "Who do you live with, and who could support you with this?", "f4"),
                Q("k6", "What would you like to know about how treatment will work?", "f6"),
                Q("k7", "What would you like to know about what diabetes will mean for you in the future?", "f7"),
            ]},
            {"title": "Explain", "options": [
                S("e1", "Your blood sugar has been higher than normal for some time, which means you have type 2 diabetes. Your body is not using insulin well, so sugar builds up in the blood.", "I see... so I really have it. Is it going to be like my mother?"),
                X("e2", "Your HbA1c of 58 mmol/mol indicates chronic hyperglycaemia consistent with type 2 diabetes mellitus due to insulin resistance and relative beta-cell dysfunction.", "I'm sorry, I didn't understand any of that. Could you explain that a bit more simply, please?", "Jargon: explain in plain language the patient can follow, and check she has understood."),
                S("e3", "Many people start with healthy eating, more activity and tablets such as metformin. Insulin is not automatically needed, and most people with type 2 diabetes do not need injections at the start.", "That's a relief about the needles. I'd rather try the diet and tablets first."),
                S("e4", "With good control and regular screening of your eyes, feet and kidneys, the complications can be prevented.", "So if I look after myself I won't lose my foot like my mother?"),
                S("e5", "For some people, losing weight and changing eating habits can bring the sugar back to normal, called remission, but it needs monitoring for life.", "Thank you. At least there is something I can do."),
                X("e6", "Don't worry, it's very mild and you won't need any treatment.", "Oh good... but my mother said it was serious. Are you sure?", "False reassurance: type 2 diabetes needs treatment and monitoring, and the patient will lose trust when she finds out."),
                X("e7", "If you don't take this seriously you could lose your foot, just like your mother.", "(She looks stricken.) I don't know what to say.", "Frightening a patient with her mother's fate is not constructive. Acknowledge the fear and explain how complications are prevented."),
            ]},
            {"title": "Respond to her feelings", "options": [
                S("r1", "I can see this reminds you of your mother's illness and it is understandable that you are frightened. I'm sorry you have been through that.", "Thank you. It has been on my mind since the call."),
                X("r2", "There is no need to be scared of needles; everyone gets diabetes these days.", "I'm not sure that helps. I really am scared.", "Dismissing a fear is not empathy. Name the feeling, then address it with facts."),
            ]},
            {"title": "Close", "options": [
                S("z1", "Can you tell me in your own words what we have discussed, and what questions do you have for me?", "So I have type 2 diabetes, I can try diet and tablets first, and I can prevent problems with checks. I think that's right."),
                S("z2", "Let's agree a plan: I will refer you to the dietitian and the diabetes education programme, we will repeat your tests and review you in three months.", "Yes, that sounds good. Thank you, doctor."),
                X("z3", "That's all I have time for. Please book at reception.", "Oh... right. I still have so many questions.", "Ending without checking understanding or agreeing a follow-up leaves the patient anxious and without a plan."),
            ]},
        ],
    },
    # --------------------------------------------------------------------------------------------------------------------------- emergency
    "Anaphylaxis — emergency management": {
        "groups": [
            {"title": "Help", "options": [
                Q("h1", "Call for help early: put out a crash call and ask for the resuscitation team and a senior doctor", "x1"),
            ]},
            {"title": "Assess: A to E", "options": [
                Q("a1", "Airway: look for stridor and swelling of the tongue and lips, and ask him to speak", "x2"),
                Q("a2", "Breathing: respiratory rate, oxygen saturation, and listen for wheeze", "x3"),
                Q("a3", "Circulation: pulse, blood pressure and capillary refill; obtain IV access and attach monitoring", "x4"),
                Q("a4", "Disability: AVPU or GCS, and capillary glucose", "x5"),
                Q("a5", "Exposure: expose him, look for a rash, and take a focused allergy history from his friend", "x6"),
            ]},
            {"title": "Treat", "options": [
                Q("t1", "Give adrenaline 0.5 mg (1 mg/mL, 1:1000) intramuscularly into the anterolateral thigh now", "x7"),
                Q("t2", "Repeat the intramuscular adrenaline after five minutes if there is no improvement", "x8"),
                Q("t3", "Give high-flow oxygen by a non-rebreather mask and a rapid intravenous fluid bolus of 0.9% saline, with him lying flat and his legs raised", "x9"),
                Q("t4", "Avoid routine corticosteroids; consider an inhaled bronchodilator for persistent wheeze without delaying adrenaline", "x10"),
                Q("t5", "Take blood for mast cell tryptase", "x11"),
                X("t6", "Give adrenaline 1 mg (1:1000) as an intravenous bolus", "Examiner: He develops a very fast, irregular pulse and chest pain and the team stops you.", "Intramuscular adrenaline into the thigh is the first-line route. An intravenous bolus of this strength is dangerous and is reserved for experts with monitoring."),
                X("t7", "Give chlorphenamine and hydrocortisone first, then reassess", "Examiner: Four minutes pass; his stridor and blood pressure get worse.", "Adrenaline must not be delayed for an antihistamine. Corticosteroids are not recommended routinely (Resuscitation Council UK, 2021)."),
                X("t8", "Wait and see whether he improves on his own", "Examiner: He is deteriorating: his voice has gone and his saturation is falling.", "Anaphylaxis progresses within minutes; treat immediately."),
                X("t9", "Send him for a CT scan of his head", "Examiner: He is too unstable to leave the department.", "Not indicated. Treat the airway, breathing and circulation first."),
            ]},
            {"title": "Plan", "options": [
                Q("d1", "Plan to observe him for a biphasic reaction, refer to allergy services, prescribe an adrenaline auto-injector and give an action plan", "x12"),
            ]},
        ],
    },
    # --------------------------------------------------------------------------------------------------------------------------- communication
    "Breaking bad news: a mass on CT": {
        "groups": [
            {"title": "Prepare", "options": [
                S("o1", "Good morning Mrs Ivanova, I'm Dr Ali. Can I confirm your name? Let's sit in this private room; I have asked that we are not interrupted.", "Thank you, doctor. Yes, I'm Mrs Ivanova."),
                Q("o2", "Before I tell you the results, what have you been told so far, and what do you understand about why you had the scan?", "f1"),
                Q("o3", "Would you like me to tell you everything in detail, or would you prefer less detail?", "f2"),
            ]},
            {"title": "Share the news", "options": [
                S("n1", "I'm afraid I have some difficult news.", "Oh... please go on."),
                Q("n2", "The scan shows a mass in the head of your pancreas, which is worrying and may be a cancer. We cannot be sure until we have further tests.", "f3"),
                X("n3", "The CT shows a pancreatic adenocarcinoma with probable hepatic involvement and we will stage it at the multidisciplinary meeting.", "I'm sorry, I'm finding it hard to take this in. Could you say that again?", "Jargon: use plain words. Also avoid certainty about the type and spread before the tests are done."),
                X("n4", "It's nothing to worry about; it is probably just gallstones.", "Oh, thank goodness. But then why was the scan so urgent?", "False reassurance: it contradicts the scan and will have to be taken back, which destroys trust."),
                X("n5", "You definitely have cancer and it cannot be cured.", "(She stares at you, unable to speak.)", "Overstates certainty: the diagnosis is not confirmed, and prognosis is not yet known."),
            ]},
            {"title": "Respond", "options": [
                S("r1", "I can see this is a terrible shock. Take your time; I'm here and I'm sorry.", "Thank you. I just didn't expect this."),
                Q("r2", "Pause, allow a silence, offer a tissue and wait for her to speak", "f4"),
                Q("r3", "Offer to explain what happens next", "f5"),
                Q("r4", "Who is at home with you, and who can support you? Would you like me to arrange for a specialist nurse to call you?", "f6"),
            ]},
            {"title": "Answer her questions", "options": [
                S("a1", "I don't know yet, and I won't guess numbers. We need more tests to know exactly what this is and what the options are, and I will be honest with you at every step.", "Thank you for being honest. I'd rather know that than be given a number."),
                X("a2", "You probably have about six months.", "(She gasps.) Six months? Is that all?", "Guessing a figure before the diagnosis is confirmed is wrong and frightening. Acknowledge the uncertainty honestly."),
                S("a3", "We will arrange a biopsy and see you urgently in the specialist multidisciplinary team clinic within days. I will make the referral today.", "Thank you. That's quick. I appreciate it."),
                X("a4", "Your GP will sort the next steps and you will hear in a few weeks.", "A few weeks? I can't wait that long.", "Vague, delayed next steps leave the patient without a plan: explain the specific tests and the urgent specialist referral."),
            ]},
            {"title": "Close", "options": [
                S("c1", "Let me summarise: the scan shows a mass that we need to investigate urgently with a biopsy, I am referring you to the specialist team, and a nurse will call you. Is that clear? Here is my contact number.", "Yes, I understand. Thank you, doctor."),
            ]},
        ],
    },
}
