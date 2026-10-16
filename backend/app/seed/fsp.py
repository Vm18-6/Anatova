"""German doctor-patient and doctor-doctor conversations, practised by choosing the best sentence ("FSP" = Fachsprachprüfung style).

A station is a script: at each step the other person speaks (German, with an English and an Arabic gloss) and the candidate chooses what to say among
three or four German sentences. One sentence is the best (score 2), others are acceptable (1) or poor (0) with a reason in English and Arabic. The other
person's next line follows the model conversation, so the learner learns the best sentence at every step; the score is the share of the best sentences.

THESE TEXTS ARE DRAFTS. The German was written for practice, not by a native-speaking physician: `REVIEW` says so and the web app shows it. Before the
stations are sold, a physician or teacher who works in German must read every sentence (the register "Sie", the idiom, the medical wording).
This is practice material in the style of the examination, not the content of the examination of any authority.
"""

from __future__ import annotations

REVIEW = {"status": "language_review_required", "note": "German drafted for practice; to be checked by a German-speaking physician or teacher before use."}


def L(de: str, en: str, ar: str) -> dict:  # noqa: N802
    return {"de": de, "en": en, "ar": ar}


def O(score: int, de: str, en: str, ar: str, why_en: str = "", why_ar: str = "") -> dict:  # noqa: N802
    return {"score": score, "de": de, "gloss": {"en": en, "ar": ar}, "why": {"en": why_en, "ar": why_ar}}


def T(de: str, ar: str, en: str) -> dict:  # noqa: N802
    return {"de": de, "ar": ar, "en": en}


STATIONS: list[dict] = [
    # ------------------------------------------------------------------------------------------------------------------------------ 1
    {
        "id": "anamnese-brustschmerz", "kind": "anamnese", "free": True, "minutes": 10,
        "title": L("Anamnese: Brustschmerzen", "History: chest pain", "أخذ التاريخ المرضي: ألم الصدر"),
        "intro": L(
            "Sie sind Arzt/Ärztin in der Notaufnahme. Herr Becker, 58 Jahre, kommt mit Schmerzen in der Brust. Führen Sie ein Anamnesegespräch.",
            "You are a doctor in the emergency department. Mr Becker, 58, comes with chest pain. Take the history.",
            "أنت طبيب في قسم الطوارئ. يأتي السيد بيكر (58 سنة) بألم في الصدر. اجرِ معه مقابلة أخذ التاريخ المرضي.",
        ),
        "steps": [
            {
                "prompt": L("Begrüßen Sie den Patienten und stellen Sie sich vor.", "Greet the patient and introduce yourself.", "رحّب بالمريض وعرّف بنفسك."),
                "other": L("Guten Tag. Ich habe seit etwa einer Stunde Schmerzen in der Brust. Ich mache mir Sorgen.",
                           "Good day. I have had pain in my chest for about an hour. I am worried.", "مساء الخير. عندي ألم في صدري منذ نحو ساعة وأنا قلق."),
                "options": [
                    O(2, "Guten Tag, Herr Becker, mein Name ist Dr. Hassan, ich bin heute für Sie zuständig. Das klingt unangenehm. Können Sie mir genauer beschreiben, was Sie spüren?",
                      "Good day, Mr Becker, my name is Dr Hassan, I am responsible for you today. That sounds unpleasant. Can you describe more exactly what you feel?",
                      "مساء الخير سيد بيكر، اسمي د. حسن وأنا المسؤول عنك اليوم. يبدو هذا مزعجاً. هل تصف لي بدقة أكبر ما تشعر به؟"),
                    O(1, "Guten Tag. Wo genau tut es weh?", "Good day. Where exactly does it hurt?", "مساء الخير. أين بالضبط يؤلمك؟",
                      "Correct and direct, but you did not introduce yourself and the question is closed.", "سؤال مباشر وصحيح، لكنك لم تعرّف بنفسك والسؤال مغلق."),
                    O(0, "Das ist bestimmt nichts Schlimmes. Machen Sie sich keine Sorgen.", "That is surely nothing serious. Do not worry.", "هذا بالتأكيد ليس خطيراً. لا تقلق.",
                      "Reassuring before you know anything is wrong, and chest pain can be a heart attack.", "الطمأنة قبل معرفة أي شيء خطأ، وألم الصدر قد يكون احتشاءً."),
                    O(0, "Setzen Sie sich hin und erzählen Sie.", "Sit down and tell.", "اجلس واحكِ.",
                      "An order, not an invitation; it sounds impolite in a German consultation.", "أمر وليس دعوة، ويبدو غير مهذب في الاستشارة الألمانية."),
                ],
            },
            {
                "prompt": L("Fragen Sie nach Beginn und Verlauf.", "Ask about the onset and the course.", "اسأل عن البداية والتطور."),
                "other": L("Es ist ein starkes Druckgefühl mitten in der Brust. Es strahlt in den linken Arm aus.",
                           "It is a strong feeling of pressure in the middle of my chest. It radiates into my left arm.", "هو إحساس قوي بالضغط في وسط الصدر وينتشر إلى ذراعي الأيسر."),
                "options": [
                    O(2, "Wann genau hat es angefangen, und ist es seitdem gleich geblieben oder schlimmer geworden?", "When exactly did it start, and has it stayed the same since or got worse?", "متى بدأ بالضبط، وهل بقي كما هو أم ازداد سوءاً؟"),
                    O(1, "Seit wann haben Sie das?", "Since when do you have this?", "منذ متى لديك هذا؟", "Acceptable, but it does not ask about the course.", "مقبول، لكنه لا يسأل عن التطور."),
                    O(0, "Sie haben bestimmt einen Herzinfarkt, stimmt's?", "You surely have a heart attack, right?", "لا بد أنك مصاب باحتشاء، أليس كذلك؟",
                      "You must not name a diagnosis to the patient at this stage; it frightens and leads the answer.", "لا تُسمِّ تشخيصاً للمريض في هذه المرحلة؛ فهو يخيفه ويوجّه الإجابة."),
                ],
            },
            {
                "prompt": L("Fragen Sie nach Begleitsymptomen.", "Ask about accompanying symptoms.", "اسأل عن الأعراض المرافقة."),
                "other": L("Vor einer Stunde beim Treppensteigen. Seitdem ist es nicht weggegangen, auch nicht in Ruhe.",
                           "An hour ago while climbing stairs. It has not gone away since, not even at rest.", "قبل ساعة أثناء صعود الدرج. ولم يزُل منذ ذلك الحين، حتى في الراحة."),
                "options": [
                    O(2, "Haben Sie zusätzlich Luftnot, Schwitzen, Übelkeit oder Schwindel bemerkt?", "Have you also noticed shortness of breath, sweating, nausea or dizziness?", "هل لاحظت أيضاً ضيق نفس أو تعرّقاً أو غثياناً أو دوخة؟"),
                    O(1, "Ist Ihnen schlecht?", "Do you feel sick?", "هل تشعر بالغثيان؟", "One symptom only; ask the whole group.", "عَرَض واحد فقط؛ اسأل عن المجموعة كلها."),
                    O(0, "Waren Sie in letzter Zeit im Urlaub?", "Have you been on holiday recently?", "هل سافرت في إجازة مؤخراً؟",
                      "Not the priority in a possible heart attack.", "ليس هذا أولوية عند احتمال احتشاء."),
                ],
            },
            {
                "prompt": L("Fragen Sie nach Vorerkrankungen und Risikofaktoren.", "Ask about previous illnesses and risk factors.", "اسأل عن الأمراض السابقة وعوامل الخطر."),
                "other": L("Ja, mir ist übel und ich schwitze stark. Atemnot habe ich auch ein bisschen.", "Yes, I feel sick and I am sweating a lot. I am a little short of breath too.", "نعم، أشعر بغثيان وأتعرّق كثيراً. وعندي ضيق نفس قليل أيضاً."),
                "options": [
                    O(2, "Haben Sie Vorerkrankungen, zum Beispiel Bluthochdruck, Diabetes oder erhöhte Cholesterinwerte? Hatten Sie schon einmal einen Herzinfarkt?",
                      "Do you have previous illnesses, for example high blood pressure, diabetes or raised cholesterol? Have you ever had a heart attack?",
                      "هل لديك أمراض سابقة مثل ارتفاع ضغط الدم أو السكري أو ارتفاع الكوليسترول؟ وهل أصبت باحتشاء من قبل؟"),
                    O(1, "Sind Sie krank?", "Are you ill?", "هل أنت مريض؟", "Too vague to be useful.", "غامض أكثر من أن يفيد."),
                    O(0, "Warum sind Sie nicht früher gekommen?", "Why did you not come earlier?", "لماذا لم تأتِ أبكر؟",
                      "It sounds like a reproach and does not help the history.", "يبدو كلوم ولا يفيد في أخذ التاريخ."),
                ],
            },
            {
                "prompt": L("Fragen Sie nach Medikamenten und Allergien.", "Ask about medicines and allergies.", "اسأل عن الأدوية والحساسية."),
                "other": L("Bluthochdruck habe ich seit Jahren und das Cholesterin ist auch zu hoch. Meine Tabletten nehme ich nicht immer.",
                           "I have had high blood pressure for years and my cholesterol is too high too. I do not always take my tablets.",
                           "عندي ارتفاع ضغط منذ سنوات وكوليسترولي مرتفع أيضاً. لا آخذ أقراصي دائماً."),
                "options": [
                    O(2, "Welche Medikamente nehmen Sie genau, und gibt es Allergien oder Unverträglichkeiten?", "Which medicines exactly do you take, and are there allergies or intolerances?", "ما الأدوية التي تأخذها بالضبط، وهل لديك حساسية أو عدم تحمّل؟"),
                    O(1, "Nehmen Sie Tabletten?", "Do you take tablets?", "هل تأخذ أقراصاً؟", "You already know that; ask which ones and about allergies.", "تعرف هذا بالفعل؛ اسأل عن أسمائها وعن الحساسية."),
                    O(0, "Wenn Sie Ihre Tabletten nicht nehmen, ist das Ihre eigene Schuld.", "If you do not take your tablets, that is your own fault.", "إذا لم تأخذ أقراصك فهذا ذنبك.",
                      "Blaming a patient in an emergency damages trust.", "لوم المريض في الطوارئ يضر بالثقة."),
                ],
            },
            {
                "prompt": L("Fragen Sie nach Rauchen und Familienanamnese.", "Ask about smoking and family history.", "اسأل عن التدخين والتاريخ العائلي."),
                "other": L("Ich nehme Ramipril und Simvastatin. Allergien habe ich keine. Ich rauche seit 30 Jahren.", "I take ramipril and simvastatin. I have no allergies. I have smoked for 30 years.", "آخذ راميبريل وسيمفاستاتين. ليس عندي حساسية. أدخّن منذ 30 سنة."),
                "options": [
                    O(2, "Danke. Wie viele Zigaretten rauchen Sie pro Tag? Und gab es in Ihrer Familie Herzinfarkte oder Schlaganfälle?", "Thank you. How many cigarettes do you smoke a day? And were there heart attacks or strokes in your family?", "شكراً. كم سيجارة تدخّن يومياً؟ وهل كان في عائلتك احتشاءات أو سكتات دماغية؟"),
                    O(1, "Wie viel rauchen Sie?", "How much do you smoke?", "كم تدخّن؟", "Fine, but the family history is missing.", "جيد، لكن ينقصه التاريخ العائلي."),
                    O(0, "Rauchen ist ungesund, das sollten Sie sofort lassen.", "Smoking is unhealthy, you should stop at once.", "التدخين مضر، عليك أن تتوقف فوراً.",
                      "A lecture does not belong in the middle of an acute history.", "المحاضرة لا مكان لها في منتصف تاريخ مرضي حاد."),
                ],
            },
            {
                "prompt": L("Erklären Sie die nächsten Schritte einfühlsam.", "Explain the next steps with empathy.", "اشرح الخطوات التالية بتعاطف."),
                "other": L("Etwa eine Schachtel pro Tag. Mein Vater hatte mit 55 einen Herzinfarkt.", "About a pack a day. My father had a heart attack at 55.", "نحو علبة يومياً. أبي أصيب باحتشاء وهو في الخامسة والخمسين."),
                "options": [
                    O(2, "Ich verstehe, dass Sie Angst haben. Wir schreiben jetzt sofort ein EKG und nehmen Blut ab, damit wir einen Herzinfarkt ausschließen oder behandeln können. Sie werden die ganze Zeit überwacht.",
                      "I understand that you are afraid. We will do an ECG right now and take blood so that we can rule out or treat a heart attack. You will be monitored the whole time.",
                      "أتفهّم خوفك. سنجري الآن فوراً تخطيط قلب ونسحب دماً لنستبعد الاحتشاء أو نعالجه. ستكون تحت المراقبة طوال الوقت."),
                    O(1, "Wir machen jetzt ein paar Untersuchungen.", "We will now do a few examinations.", "سنجري الآن بعض الفحوص.", "Too vague: say which and why.", "غامض؛ قل أي فحوص ولماذا."),
                    O(0, "Gehen Sie bitte nach Hause und kommen Sie morgen wieder.", "Please go home and come back tomorrow.", "اذهب إلى البيت وعد غداً.",
                      "Dangerous: possible heart attack needs immediate assessment.", "خطر: احتمال الاحتشاء يتطلب تقييماً فورياً."),
                ],
            },
            {
                "prompt": L("Fassen Sie zusammen und fragen Sie nach offenen Fragen.", "Summarise and ask for open questions.", "لخّص واسأل عن أي أسئلة."),
                "other": L("Okay. Muss ich dann im Krankenhaus bleiben?", "Okay. Will I then have to stay in hospital?", "حسناً. هل سأضطر للبقاء في المستشفى؟"),
                "options": [
                    O(2, "Das hängt vom Ergebnis ab. Wahrscheinlich bleiben Sie zur Überwachung bei uns. Ich fasse kurz zusammen: Druck in der Brust seit einer Stunde mit Ausstrahlung in den linken Arm. Habe ich etwas vergessen? Haben Sie noch Fragen?",
                      "That depends on the result. Probably you will stay with us for monitoring. Let me summarise: pressure in the chest for an hour radiating into the left arm. Have I forgotten anything? Do you have more questions?",
                      "هذا يتوقف على النتيجة. غالباً ستبقى عندنا للمراقبة. ألخّص: ضغط في الصدر منذ ساعة ينتشر إلى الذراع الأيسر. هل نسيتُ شيئاً؟ هل لديك أسئلة أخرى؟"),
                    O(1, "Mal sehen.", "We will see.", "سنرى.", "Too short for a worried patient.", "قصير جداً لمريض قلق."),
                    O(0, "Das ist nicht Ihre Entscheidung.", "That is not your decision.", "هذا ليس قرارك.",
                      "It ignores the patient's right to be informed.", "يتجاهل حق المريض في أن يُعلَم."),
                ],
            },
        ],
        "glossary": [
            T("die Brustschmerzen", "ألم الصدر", "chest pain"), T("das Druckgefühl", "إحساس بالضغط", "feeling of pressure"), T("ausstrahlen", "ينتشر (الألم)", "to radiate"),
            T("die Atemnot / die Luftnot", "ضيق التنفس", "shortness of breath"), T("die Übelkeit", "غثيان", "nausea"), T("schwitzen", "يتعرّق", "to sweat"),
            T("die Vorerkrankungen", "الأمراض السابقة", "previous illnesses"), T("der Bluthochdruck", "ارتفاع ضغط الدم", "high blood pressure"),
            T("die Unverträglichkeit", "عدم تحمّل (دواء/طعام)", "intolerance"), T("der Herzinfarkt", "احتشاء عضلة القلب", "heart attack"),
            T("Blut abnehmen", "سحب دم", "to take blood"), T("ein EKG schreiben", "عمل تخطيط قلب", "to record an ECG"), T("überwachen", "يراقب", "to monitor"),
        ],
    },
    # ------------------------------------------------------------------------------------------------------------------------------ 2
    {
        "id": "anamnese-bauchschmerz", "kind": "anamnese", "free": False, "minutes": 10,
        "title": L("Anamnese: Bauchschmerzen", "History: abdominal pain", "أخذ التاريخ المرضي: ألم البطن"),
        "intro": L(
            "Sie sind Arzt/Ärztin in der Notaufnahme. Frau Schneider, 34 Jahre, hat seit gestern Abend Bauchschmerzen. Führen Sie ein Anamnesegespräch.",
            "You are a doctor in the emergency department. Mrs Schneider, 34, has had abdominal pain since last evening. Take the history.",
            "أنت طبيب في الطوارئ. السيدة شنايدر (34 سنة) تشتكي من ألم في البطن منذ مساء أمس. اجرِ معها مقابلة أخذ التاريخ.",
        ),
        "steps": [
            {
                "prompt": L("Begrüßen Sie die Patientin und eröffnen Sie das Gespräch.", "Greet the patient and open the conversation.", "رحّب بالمريضة وافتح الحوار."),
                "other": L("Guten Tag. Ich habe seit gestern Abend starke Bauchschmerzen und mir ist schlecht.", "Good day. I have had strong abdominal pain since last evening and I feel sick.", "مساء الخير. عندي ألم شديد في البطن منذ مساء أمس وأشعر بغثيان."),
                "options": [
                    O(2, "Guten Tag, Frau Schneider, ich bin Dr. Hassan und kümmere mich heute um Sie. Das tut mir leid. Wo genau haben Sie die Schmerzen?",
                      "Good day, Mrs Schneider, I am Dr Hassan and I will look after you today. I am sorry to hear that. Where exactly is the pain?",
                      "مساء الخير سيدة شنايدر، أنا د. حسن وسأعتني بك اليوم. آسف لذلك. أين بالضبط الألم؟"),
                    O(1, "Guten Tag. Sie haben Bauchschmerzen, ja?", "Good day. You have abdominal pain, yes?", "مساء الخير. عندك ألم بطن، نعم؟", "You repeat what you were told and you do not introduce yourself.", "تكرر ما قيل لك ولا تعرّف بنفسك."),
                    O(0, "Das ist wahrscheinlich nur eine Magenverstimmung.", "That is probably just an upset stomach.", "هذا على الأرجح اضطراب معدة بسيط.", "A conclusion before the history.", "استنتاج قبل أخذ التاريخ."),
                ],
            },
            {
                "prompt": L("Fragen Sie nach Art und Stärke des Schmerzes.", "Ask about the kind and the strength of the pain.", "اسأل عن نوع الألم وشدته."),
                "other": L("Angefangen hat es um den Nabel herum, jetzt ist der Schmerz unten rechts.", "It started around the navel, now the pain is lower right.", "بدأ حول السرّة والآن الألم في أسفل اليمين."),
                "options": [
                    O(2, "Wie würden Sie den Schmerz beschreiben: stechend, krampfartig oder dumpf? Und wie stark ist er auf einer Skala von 0 bis 10?",
                      "How would you describe the pain: stabbing, cramping or dull? And how strong is it on a scale from 0 to 10?", "كيف تصفين الألم: طاعن أم تقلصي أم مبهم؟ وما شدته من 0 إلى 10؟"),
                    O(1, "Ist der Schmerz schlimm?", "Is the pain bad?", "هل الألم شديد؟", "Does not tell you the kind or a number.", "لا يعطيك نوع الألم ولا رقماً."),
                    O(0, "Haben Sie eine Blinddarmentzündung?", "Do you have appendicitis?", "هل عندك التهاب زائدة؟", "The doctor asks the questions; the patient cannot know the diagnosis.", "الطبيب هو من يسأل؛ والمريضة لا تعرف التشخيص."),
                ],
            },
            {
                "prompt": L("Fragen Sie nach Begleitsymptomen.", "Ask about accompanying symptoms.", "اسأل عن الأعراض المرافقة."),
                "other": L("Eher stechend, ungefähr 8 von 10. Bei Bewegung wird es schlimmer.", "More stabbing, about 8 out of 10. It gets worse when I move.", "طاعن أكثر، نحو 8 من 10. ويزداد مع الحركة."),
                "options": [
                    O(2, "Haben Sie Fieber oder Erbrechen gehabt? Wie sind Appetit, Stuhlgang und Wasserlassen?", "Have you had fever or vomiting? How are your appetite, bowel movements and urination?", "هل حدثت حرارة أو قيء؟ وكيف الشهية والتبرّز والتبوّل؟"),
                    O(1, "Haben Sie Fieber?", "Do you have a fever?", "هل عندك حرارة؟", "Good question, but only one of several.", "سؤال جيد لكنه واحد من عدة أسئلة."),
                    O(1, "Was haben Sie gestern gegessen?", "What did you eat yesterday?", "ماذا أكلتِ أمس؟", "Useful later; first the symptoms that guide the urgency.", "مفيد لاحقاً؛ أولاً الأعراض التي تحدد الاستعجال."),
                    O(0, "Hören Sie auf zu jammern, das geht vorbei.", "Stop whining, it will pass.", "كفّي عن التذمّر، سيمر هذا.", "No empathy; unacceptable.", "بلا تعاطف؛ غير مقبول."),
                ],
            },
            {
                "prompt": L("Stellen Sie die gynäkologische Frage taktvoll.", "Ask the gynaecological question tactfully.", "اسأل السؤال النسائي بلباقة."),
                "other": L("Fieber hatte ich 38,2. Ich habe zweimal erbrochen und habe keinen Appetit.", "I had a fever of 38.2. I vomited twice and I have no appetite.", "كانت حرارتي 38.2. تقيأت مرتين وليس عندي شهية."),
                "options": [
                    O(2, "Ich muss Ihnen auch eine persönliche Frage stellen: Wann war Ihre letzte Regelblutung, und könnten Sie schwanger sein?", "I also have to ask you a personal question: when was your last period, and could you be pregnant?", "عليّ أن أطرح عليك سؤالاً شخصياً: متى كانت آخر دورة، وهل يُحتمل أن تكوني حاملاً؟"),
                    O(1, "Sind Sie schwanger?", "Are you pregnant?", "هل أنتِ حامل؟", "Too abrupt; announce the personal question first.", "مباشر جداً؛ مهّد للسؤال الشخصي أولاً."),
                    O(0, "Wie viele Partner haben Sie?", "How many partners do you have?", "كم شريكاً لديك؟", "Not relevant now and intrusive.", "غير مناسب الآن وفيه تطفّل."),
                ],
            },
            {
                "prompt": L("Fragen Sie nach Vorerkrankungen, Operationen, Medikamenten und Allergien.", "Ask about previous illnesses, operations, medicines and allergies.", "اسأل عن الأمراض السابقة والعمليات والأدوية والحساسية."),
                "other": L("Meine Periode war vor zwei Wochen. Schwanger bin ich nicht.", "My period was two weeks ago. I am not pregnant.", "كانت دورتي قبل أسبوعين. لستُ حاملاً."),
                "options": [
                    O(2, "Danke. Haben Sie Vorerkrankungen oder frühere Operationen, nehmen Sie regelmäßig Medikamente und gibt es Allergien?", "Thank you. Do you have previous illnesses or operations, do you take medicines regularly and are there allergies?", "شكراً. هل عندك أمراض سابقة أو عمليات، وهل تأخذين أدوية بانتظام، وهل لديك حساسية؟"),
                    O(1, "Sind Sie sonst gesund?", "Are you otherwise healthy?", "هل أنتِ بخير بخلاف ذلك؟", "Too general to cover operations, medicines and allergies.", "عام جداً ولا يشمل العمليات والأدوية والحساسية."),
                    O(0, "Dann ist es sicher nichts Gynäkologisches.", "Then it is certainly nothing gynaecological.", "إذن ليس هذا نسائياً بالتأكيد.", "A conclusion too early: ectopic pregnancy and ovarian causes remain possible.", "استنتاج مبكر: الحمل خارج الرحم وأسباب المبيض ما زالت واردة."),
                ],
            },
            {
                "prompt": L("Kündigen Sie die körperliche Untersuchung an.", "Announce the physical examination.", "أعلن عن الفحص السريري."),
                "other": L("Ich hatte keine Operationen. Ich nehme nur die Pille. Allergien habe ich keine.", "I have had no operations. I only take the pill. I have no allergies.", "لم أجرِ أي عملية. آخذ حبوب منع الحمل فقط. ليس عندي حساسية."),
                "options": [
                    O(2, "Ich möchte Ihren Bauch jetzt vorsichtig untersuchen. Bitte legen Sie sich auf die Liege und entspannen Sie die Bauchdecke. Sagen Sie mir, wenn es wehtut.",
                      "I would like to examine your abdomen carefully now. Please lie on the couch and relax your abdominal wall. Tell me when it hurts.",
                      "أود فحص بطنك الآن بحذر. تفضّلي بالاستلقاء على السرير وارخي جدار البطن. أخبريني عندما يؤلمك."),
                    O(1, "Legen Sie sich hin.", "Lie down.", "استلقي.", "No explanation and no please.", "بلا شرح وبلا كلمة من فضلك."),
                    O(0, "Ich drücke jetzt fest auf Ihren Bauch.", "I will press firmly on your abdomen now.", "سأضغط الآن بقوة على بطنك.", "No consent and no care for a painful abdomen.", "بلا موافقة وبلا مراعاة لبطن مؤلم."),
                ],
            },
            {
                "prompt": L("Erklären Sie den Verdacht und das weitere Vorgehen.", "Explain the suspicion and the next steps.", "اشرح الاشتباه والخطوات التالية."),
                "other": L("Autsch! Wenn Sie loslassen, tut es noch mehr weh.", "Ouch! When you let go it hurts even more.", "آه! عندما تتركني يؤلمني أكثر."),
                "options": [
                    O(2, "Danke, das ist eine wichtige Information. Nach Ihren Beschwerden kommt eine Entzündung des Blinddarms infrage. Wir nehmen Blut ab, machen einen Ultraschall, und die Chirurgen schauen sich das ebenfalls an.",
                      "Thank you, that is important information. From your complaints an inflammation of the appendix is possible. We will take blood, do an ultrasound, and the surgeons will look at it too.",
                      "شكراً، هذه معلومة مهمة. من شكواك قد يكون هناك التهاب في الزائدة. سنسحب دماً ونجري موجات فوق صوتية، وسيراك الجراحون أيضاً."),
                    O(1, "Wir müssen noch Untersuchungen machen.", "We still have to do examinations.", "علينا إجراء المزيد من الفحوص.", "True but vague; name the suspicion and the tests.", "صحيح لكنه غامض؛ سمِّ الاشتباه والفحوص."),
                    O(0, "Das ist ein Blinddarm, Sie müssen sofort operiert werden.", "That is the appendix, you must be operated on at once.", "هذه زائدة، يجب أن تُجرى لك عملية فوراً.", "A firm diagnosis and a decision before the tests, with no explanation.", "تشخيص جازم وقرار قبل الفحوص بلا تفسير."),
                ],
            },
            {
                "prompt": L("Gehen Sie auf die Angst ein und geben Sie Anweisungen.", "Respond to the fear and give instructions.", "تعامل مع الخوف وأعطِ التعليمات."),
                "other": L("Muss ich operiert werden? Ich habe Angst.", "Do I have to be operated on? I am afraid.", "هل يجب أن أُجري عملية؟ أنا خائفة."),
                "options": [
                    O(2, "Ich verstehe Ihre Sorge. Ob eine Operation nötig ist, entscheiden wir nach den Untersuchungen gemeinsam mit Ihnen. Bitte essen und trinken Sie vorerst nichts. Haben Sie noch Fragen?",
                      "I understand your concern. Whether an operation is necessary we will decide together with you after the examinations. Please do not eat or drink anything for now. Do you have more questions?",
                      "أتفهّم قلقك. هل العملية ضرورية سنقرر ذلك معك بعد الفحوص. من فضلك لا تأكلي ولا تشربي شيئاً الآن. هل لديك أسئلة أخرى؟"),
                    O(1, "Das sehen wir dann.", "We will see then.", "سنرى حينها.", "No information and no instruction not to eat.", "بلا معلومة وبلا تعليمة بعدم الأكل."),
                    O(0, "Das ist eine Routine-OP, da gibt es nichts zu fürchten.", "It is a routine operation, there is nothing to fear.", "هذه عملية روتينية ولا داعي للخوف.", "Dismissing the fear instead of answering it.", "تجاهل الخوف بدل الإجابة عنه."),
                ],
            },
        ],
        "glossary": [
            T("die Bauchschmerzen", "ألم البطن", "abdominal pain"), T("der Blinddarm", "الزائدة الدودية", "appendix"), T("stechend", "طاعن (كالطعن)", "stabbing"),
            T("krampfartig", "تقلصي", "cramping"), T("dumpf", "مبهم / ثقيل", "dull"), T("das Erbrechen", "قيء", "vomiting"), T("der Appetit", "الشهية", "appetite"),
            T("der Stuhlgang", "التبرّز", "bowel movement"), T("das Wasserlassen", "التبوّل", "urination"), T("die Regelblutung", "الدورة الشهرية", "period"),
            T("schwanger", "حامل", "pregnant"), T("die Bauchdecke", "جدار البطن", "abdominal wall"), T("der Ultraschall", "الموجات فوق الصوتية", "ultrasound"),
            T("nüchtern bleiben", "البقاء صائماً", "to stay nil by mouth"),
        ],
    },
    # ------------------------------------------------------------------------------------------------------------------------------ 3
    {
        "id": "arzt-arzt-pneumonie", "kind": "arzt-arzt", "free": False, "minutes": 8,
        "title": L("Arzt-Arzt-Gespräch: Patientenübergabe bei Pneumonie", "Doctor-to-doctor: handing over a patient with pneumonia", "حوار بين طبيبين: تسليم مريض بالتهاب رئوي"),
        "intro": L(
            "Sie sind Assistenzarzt/-ärztin. Sie stellen dem Oberarzt Dr. Weber Herrn Krause, 72 Jahre, vor. Strukturieren Sie die Übergabe.",
            "You are a junior doctor. You present Mr Krause, 72, to the consultant Dr Weber. Structure the handover.",
            "أنت طبيب مقيم. تقدّم للأخصائي د. فيبر السيد كراوزه (72 سنة). نظّم تسليم الحالة.",
        ),
        "steps": [
            {
                "prompt": L("Stellen Sie den Patienten in einem Satz vor.", "Present the patient in one sentence.", "قدّم المريض في جملة واحدة."),
                "other": L("Guten Morgen. Sie haben mich wegen eines Patienten angerufen. Worum geht es?", "Good morning. You called me about a patient. What is it about?", "صباح الخير. اتصلتَ بي بخصوص مريض. ما الموضوع؟"),
                "options": [
                    O(2, "Guten Morgen, Herr Dr. Weber. Ich möchte Ihnen Herrn Krause vorstellen, 72 Jahre alt, der heute mit Fieber, Husten und Atemnot in die Notaufnahme gekommen ist.",
                      "Good morning, Dr Weber. I would like to present Mr Krause, 72 years old, who came to the emergency department today with fever, cough and shortness of breath.",
                      "صباح الخير د. فيبر. أودّ أن أقدّم لك السيد كراوزه، 72 سنة، الذي جاء اليوم إلى الطوارئ بحرارة وسعال وضيق نفس."),
                    O(1, "Da ist ein Patient mit Husten.", "There is a patient with a cough.", "هناك مريض بسعال.", "No name, age or reason for the call.", "بلا اسم ولا عمر ولا سبب للاتصال."),
                    O(0, "Kommen Sie einfach mit, dann sehen Sie es selbst.", "Just come along and you will see for yourself.", "تعال معي وسترى بنفسك.", "A handover is spoken in a structure; do not avoid it.", "التسليم يُقال بتنظيم؛ لا تتجنبه."),
                ],
            },
            {
                "prompt": L("Berichten Sie die Anamnese.", "Report the history.", "اعرض التاريخ المرضي."),
                "other": L("Was berichtet der Patient?", "What does the patient report?", "ماذا يقول المريض؟"),
                "options": [
                    O(2, "Seit drei Tagen hat er Husten mit gelblichem Auswurf, Fieber bis 39 Grad und zunehmende Atemnot. Vorerkrankungen sind COPD und Bluthochdruck. Er raucht seit vielen Jahren.",
                      "For three days he has had a cough with yellowish sputum, fever up to 39 degrees and increasing shortness of breath. Previous illnesses are COPD and high blood pressure. He has smoked for many years.",
                      "منذ ثلاثة أيام عنده سعال مع بلغم مصفرّ وحرارة حتى 39 درجة وضيق نفس متزايد. أمراضه السابقة: مرض الانسداد الرئوي المزمن وارتفاع ضغط الدم. يدخّن منذ سنوات طويلة."),
                    O(1, "Er hustet schon länger und fühlt sich schlecht.", "He has been coughing for a while and feels bad.", "يسعل منذ مدة ويشعر بسوء.", "Not precise: duration, sputum, fever and risk factors are missing.", "غير دقيق: تنقصه المدة والبلغم والحرارة وعوامل الخطر."),
                    O(0, "Der Patient erzählt viel, aber das meiste ist nicht wichtig.", "The patient says a lot, but most of it is not important.", "المريض يتكلم كثيراً لكن معظمه غير مهم.", "A colleague wants the facts, not your opinion of the talk.", "الزميل يريد الحقائق لا رأيك في الكلام."),
                ],
            },
            {
                "prompt": L("Nennen Sie Vitalparameter und Befund.", "Give the vital signs and the findings.", "اذكر العلامات الحيوية والفحص."),
                "other": L("Wie sind die Vitalparameter und der klinische Befund?", "What are the vital signs and the clinical findings?", "ما العلامات الحيوية ونتيجة الفحص السريري؟"),
                "options": [
                    O(2, "Blutdruck 130 zu 80, Puls 105, Temperatur 38,9 Grad, Atemfrequenz 24, Sauerstoffsättigung 89 Prozent unter Raumluft. Über der rechten Lunge hört man feuchte Rasselgeräusche.",
                      "Blood pressure 130 over 80, pulse 105, temperature 38.9 degrees, respiratory rate 24, oxygen saturation 89 per cent on room air. Over the right lung moist crackles are heard.",
                      "ضغط الدم 130 على 80، النبض 105، الحرارة 38.9، معدل التنفس 24، تشبّع الأكسجين 89% على الهواء الجوي. تُسمع خراخر رطبة فوق الرئة اليمنى."),
                    O(1, "Die Werte sind nicht gut, die Sättigung ist niedrig.", "The values are not good, the saturation is low.", "القيم ليست جيدة، والتشبّع منخفض.", "Give the numbers, not an impression.", "اذكر الأرقام لا الانطباع."),
                    O(0, "Ich habe die Vitalparameter noch nicht gemessen.", "I have not yet measured the vital signs.", "لم أقِس العلامات الحيوية بعد.", "Vital signs come first in every patient with shortness of breath.", "العلامات الحيوية أولاً عند كل مريض بضيق نفس."),
                ],
            },
            {
                "prompt": L("Berichten Sie, was Sie bereits veranlasst haben.", "Report what you have already arranged.", "اذكر ما طلبته بالفعل."),
                "other": L("Was haben Sie veranlasst?", "What have you arranged?", "ماذا طلبتَ؟"),
                "options": [
                    O(2, "Ich habe Blutkulturen abgenommen, ein Labor mit Entzündungswerten veranlasst und ein Röntgenbild des Thorax angefordert. Der Patient bekommt zwei Liter Sauerstoff über die Nasenbrille.",
                      "I have taken blood cultures, arranged a laboratory test with inflammatory markers and requested a chest X-ray. The patient is getting two litres of oxygen through nasal prongs.",
                      "سحبتُ مزارع دم وطلبتُ تحاليل تشمل مؤشرات الالتهاب وطلبتُ أشعة صدر. يتلقى المريض لترين من الأكسجين عبر القنية الأنفية."),
                    O(1, "Ich habe ein paar Untersuchungen angeordnet.", "I have ordered a few tests.", "طلبتُ بعض الفحوص.", "Name them; the consultant needs to know which.", "سمِّها؛ الأخصائي يحتاج أن يعرف أيها."),
                    O(0, "Ich habe nichts gemacht, bis Sie da sind.", "I have done nothing until you are here.", "لم أفعل شيئاً حتى تحضر.", "A saturation of 89 per cent needs action now.", "تشبّع 89% يحتاج إلى تصرف الآن."),
                ],
            },
            {
                "prompt": L("Nennen Sie Verdachtsdiagnose und Differenzialdiagnosen.", "Name the working diagnosis and the differential diagnoses.", "اذكر التشخيص المرجّح والتشخيصات التفريقية."),
                "other": L("Und woran denken Sie?", "And what are you thinking of?", "وبماذا تفكر؟"),
                "options": [
                    O(2, "Ich denke an eine ambulant erworbene Pneumonie, differenzialdiagnostisch an eine Exazerbation der COPD oder eine Lungenembolie.",
                      "I think of a community-acquired pneumonia, and as differential diagnoses a COPD exacerbation or a pulmonary embolism.",
                      "أفكر في التهاب رئوي مكتسب من المجتمع، وتفريقياً تفاقم مرض الانسداد الرئوي المزمن أو انصمام رئوي."),
                    O(1, "Ich glaube, er hat eine Lungenentzündung.", "I think he has pneumonia.", "أظن أنه مصاب بالتهاب رئوي.", "Right idea, but no differential diagnosis.", "الفكرة صحيحة لكن بلا تشخيص تفريقي."),
                    O(0, "Es ist definitiv eine Lungenentzündung, weitere Diagnostik ist nicht nötig.", "It is definitely pneumonia, no further tests are needed.", "إنه التهاب رئوي بالتأكيد ولا حاجة لمزيد من الفحوص.", "Too certain before the X-ray.", "جازم أكثر من اللازم قبل الأشعة."),
                ],
            },
            {
                "prompt": L("Schlagen Sie das weitere Vorgehen vor.", "Propose the next steps.", "اقترح الخطوات التالية."),
                "other": L("Wie geht es weiter?", "How do we proceed?", "كيف نتابع؟"),
                "options": [
                    O(2, "Ich schlage vor, nach dem Röntgenbild eine antibiotische Therapie zu beginnen, den Patienten stationär aufzunehmen und die Sauerstoffsättigung engmaschig zu überwachen. Wie sehen Sie das?",
                      "I suggest starting antibiotic treatment after the X-ray, admitting the patient and monitoring the oxygen saturation closely. How do you see it?",
                      "أقترح بدء العلاج بالمضاد الحيوي بعد الأشعة، وإدخال المريض إلى المستشفى ومراقبة التشبّع عن كثب. ما رأيك؟"),
                    O(1, "Wir sollten ihm Antibiotika geben.", "We should give him antibiotics.", "ينبغي أن نعطيه مضاداً حيوياً.", "No admission, no monitoring, and no question to the consultant.", "بلا إدخال ولا مراقبة ولا سؤال للأخصائي."),
                    O(0, "Ich schicke ihn mit Tabletten nach Hause.", "I send him home with tablets.", "سأرسله إلى البيت بأقراص.", "Unsafe with a saturation of 89 per cent.", "غير آمن مع تشبّع 89%."),
                ],
            },
            {
                "prompt": L("Schließen Sie das Gespräch professionell ab.", "Close the conversation professionally.", "اختم الحوار بمهنية."),
                "other": L("Gut. Haben Sie noch Fragen oder etwas, das ich wissen muss?", "Good. Do you have more questions or anything I need to know?", "جيد. هل لديك أسئلة أخرى أو شيء يجب أن أعرفه؟"),
                "options": [
                    O(2, "Ja: Allergien sind keine bekannt, und die Angehörigen sind informiert. Ich melde mich, sobald das Röntgenbild vorliegt.", "Yes: no allergies are known and the relatives are informed. I will get back to you as soon as the X-ray is available.", "نعم: لا حساسية معروفة والأقارب مُطَّلعون. سأتصل بك فور وصول الأشعة."),
                    O(1, "Nein, alles gut.", "No, all good.", "لا، كل شيء جيد.", "You miss the chance to confirm what is safety-relevant and the next contact.", "تفوّت فرصة تأكيد ما يخص السلامة والتواصل التالي."),
                    O(0, "Das war's, tschüss.", "That is it, bye.", "هذا كل شيء، إلى اللقاء.", "Too informal for a colleague of higher rank.", "غير رسمي أكثر من اللازم مع زميل أعلى رتبة."),
                ],
            },
        ],
        "glossary": [
            T("die Übergabe", "تسليم الحالة", "handover"), T("die Vitalparameter", "العلامات الحيوية", "vital signs"), T("die Sauerstoffsättigung", "تشبّع الأكسجين", "oxygen saturation"),
            T("die Blutkulturen", "مزارع الدم", "blood cultures"), T("das Röntgenbild des Thorax", "أشعة الصدر", "chest X-ray"), T("der Auswurf", "البلغم", "sputum"),
            T("das Rasselgeräusch", "الخراخر", "crackles"), T("ambulant erworbene Pneumonie", "التهاب رئوي مكتسب من المجتمع", "community-acquired pneumonia"),
            T("die Exazerbation", "التفاقم", "exacerbation"), T("die Differenzialdiagnose", "التشخيص التفريقي", "differential diagnosis"), T("stationär aufnehmen", "إدخال إلى المستشفى", "to admit"),
            T("das Procedere", "خطة المتابعة", "the plan / procedure"), T("die Nasenbrille", "القنية الأنفية", "nasal prongs"),
        ],
    },
]
