0001  # German conversation stations: review copy
0002  
0003  Check every German sentence (register Sie, idiom, medical wording) and whether the best sentence (score 2) is really best and the weaker ones (1, 0) really weaker.
0004  Return corrections as: `Line 0042 - replace ... with ... because ...`.
0005  
0006  ## anamnese-brustschmerz: Anamnese: Brustschmerzen
0007  Intro (DE): Sie sind Arzt/Ärztin in der Notaufnahme. Herr Becker, 58 Jahre, kommt mit Schmerzen in der Brust. Führen Sie ein Anamnesegespräch.
0008  ### Step 1
0009  Task (EN): Greet the patient and introduce yourself.
0010  Other person (DE): Guten Tag. Ich habe seit etwa einer Stunde Schmerzen in der Brust. Ich mache mir Sorgen.
0011  - [2] Guten Tag, Herr Becker, mein Name ist Dr. Hassan, ich bin heute für Sie zuständig. Das klingt unangenehm. Können Sie mir genauer beschreiben, was Sie spüren?
0012  - [1] Guten Tag. Wo genau tut es weh?
0013      - why (EN): Correct and direct, but you did not introduce yourself and the question is closed.
0014  - [0] Das ist bestimmt nichts Schlimmes. Machen Sie sich keine Sorgen.
0015      - why (EN): Reassuring before you know anything is wrong, and chest pain can be a heart attack.
0016  - [0] Setzen Sie sich hin und erzählen Sie.
0017      - why (EN): An order, not an invitation; it sounds impolite in a German consultation.
0018  ### Step 2
0019  Task (EN): Ask about the onset and the course.
0020  Other person (DE): Es ist ein starkes Druckgefühl mitten in der Brust. Es strahlt in den linken Arm aus.
0021  - [2] Wann genau hat es angefangen, und ist es seitdem gleich geblieben oder schlimmer geworden?
0022  - [1] Seit wann haben Sie das?
0023      - why (EN): Acceptable, but it does not ask about the course.
0024  - [0] Sie haben bestimmt einen Herzinfarkt, stimmt's?
0025      - why (EN): You must not name a diagnosis to the patient at this stage; it frightens and leads the answer.
0026  ### Step 3
0027  Task (EN): Ask about accompanying symptoms.
0028  Other person (DE): Vor einer Stunde beim Treppensteigen. Seitdem ist es nicht weggegangen, auch nicht in Ruhe.
0029  - [2] Haben Sie zusätzlich Luftnot, Schwitzen, Übelkeit oder Schwindel bemerkt?
0030  - [1] Ist Ihnen schlecht?
0031      - why (EN): One symptom only; ask the whole group.
0032  - [0] Waren Sie in letzter Zeit im Urlaub?
0033      - why (EN): Not the priority in a possible heart attack.
0034  ### Step 4
0035  Task (EN): Ask about previous illnesses and risk factors.
0036  Other person (DE): Ja, mir ist übel und ich schwitze stark. Atemnot habe ich auch ein bisschen.
0037  - [2] Haben Sie Vorerkrankungen, zum Beispiel Bluthochdruck, Diabetes oder erhöhte Cholesterinwerte? Hatten Sie schon einmal einen Herzinfarkt?
0038  - [1] Sind Sie krank?
0039      - why (EN): Too vague to be useful.
0040  - [0] Warum sind Sie nicht früher gekommen?
0041      - why (EN): It sounds like a reproach and does not help the history.
0042  ### Step 5
0043  Task (EN): Ask about medicines and allergies.
0044  Other person (DE): Bluthochdruck habe ich seit Jahren und das Cholesterin ist auch zu hoch. Meine Tabletten nehme ich nicht immer.
0045  - [2] Welche Medikamente nehmen Sie genau, und gibt es Allergien oder Unverträglichkeiten?
0046  - [1] Nehmen Sie Tabletten?
0047      - why (EN): You already know that; ask which ones and about allergies.
0048  - [0] Wenn Sie Ihre Tabletten nicht nehmen, ist das Ihre eigene Schuld.
0049      - why (EN): Blaming a patient in an emergency damages trust.
0050  ### Step 6
0051  Task (EN): Ask about smoking and family history.
0052  Other person (DE): Ich nehme Ramipril und Simvastatin. Allergien habe ich keine. Ich rauche seit 30 Jahren.
0053  - [2] Danke. Wie viele Zigaretten rauchen Sie pro Tag? Und gab es in Ihrer Familie Herzinfarkte oder Schlaganfälle?
0054  - [1] Wie viel rauchen Sie?
0055      - why (EN): Fine, but the family history is missing.
0056  - [0] Rauchen ist ungesund, das sollten Sie sofort lassen.
0057      - why (EN): A lecture does not belong in the middle of an acute history.
0058  ### Step 7
0059  Task (EN): Explain the next steps with empathy.
0060  Other person (DE): Etwa eine Schachtel pro Tag. Mein Vater hatte mit 55 einen Herzinfarkt.
0061  - [2] Ich verstehe, dass Sie Angst haben. Wir schreiben jetzt sofort ein EKG und nehmen Blut ab, damit wir einen Herzinfarkt ausschließen oder behandeln können. Sie werden die ganze Zeit überwacht.
0062  - [1] Wir machen jetzt ein paar Untersuchungen.
0063      - why (EN): Too vague: say which and why.
0064  - [0] Gehen Sie bitte nach Hause und kommen Sie morgen wieder.
0065      - why (EN): Dangerous: possible heart attack needs immediate assessment.
0066  ### Step 8
0067  Task (EN): Summarise and ask for open questions.
0068  Other person (DE): Okay. Muss ich dann im Krankenhaus bleiben?
0069  - [2] Das hängt vom Ergebnis ab. Wahrscheinlich bleiben Sie zur Überwachung bei uns. Ich fasse kurz zusammen: Druck in der Brust seit einer Stunde mit Ausstrahlung in den linken Arm. Habe ich etwas vergessen? Haben Sie noch Fragen?
0070  - [1] Mal sehen.
0071      - why (EN): Too short for a worried patient.
0072  - [0] Das ist nicht Ihre Entscheidung.
0073      - why (EN): It ignores the patient's right to be informed.
0074  ### Glossary
0075  - die Brustschmerzen = chest pain / ألم الصدر
0076  - das Druckgefühl = feeling of pressure / إحساس بالضغط
0077  - ausstrahlen = to radiate / ينتشر (الألم)
0078  - die Atemnot / die Luftnot = shortness of breath / ضيق التنفس
0079  - die Übelkeit = nausea / غثيان
0080  - schwitzen = to sweat / يتعرّق
0081  - die Vorerkrankungen = previous illnesses / الأمراض السابقة
0082  - der Bluthochdruck = high blood pressure / ارتفاع ضغط الدم
0083  - die Unverträglichkeit = intolerance / عدم تحمّل (دواء/طعام)
0084  - der Herzinfarkt = heart attack / احتشاء عضلة القلب
0085  - Blut abnehmen = to take blood / سحب دم
0086  - ein EKG schreiben = to record an ECG / عمل تخطيط قلب
0087  - überwachen = to monitor / يراقب
0088  
0089  ## anamnese-bauchschmerz: Anamnese: Bauchschmerzen
0090  Intro (DE): Sie sind Arzt/Ärztin in der Notaufnahme. Frau Schneider, 34 Jahre, hat seit gestern Abend Bauchschmerzen. Führen Sie ein Anamnesegespräch.
0091  ### Step 1
0092  Task (EN): Greet the patient and open the conversation.
0093  Other person (DE): Guten Tag. Ich habe seit gestern Abend starke Bauchschmerzen und mir ist schlecht.
0094  - [2] Guten Tag, Frau Schneider, ich bin Dr. Hassan und kümmere mich heute um Sie. Das tut mir leid. Wo genau haben Sie die Schmerzen?
0095  - [1] Guten Tag. Sie haben Bauchschmerzen, ja?
0096      - why (EN): You repeat what you were told and you do not introduce yourself.
0097  - [0] Das ist wahrscheinlich nur eine Magenverstimmung.
0098      - why (EN): A conclusion before the history.
0099  ### Step 2
0100  Task (EN): Ask about the kind and the strength of the pain.
0101  Other person (DE): Angefangen hat es um den Nabel herum, jetzt ist der Schmerz unten rechts.
0102  - [2] Wie würden Sie den Schmerz beschreiben: stechend, krampfartig oder dumpf? Und wie stark ist er auf einer Skala von 0 bis 10?
0103  - [1] Ist der Schmerz schlimm?
0104      - why (EN): Does not tell you the kind or a number.
0105  - [0] Haben Sie eine Blinddarmentzündung?
0106      - why (EN): The doctor asks the questions; the patient cannot know the diagnosis.
0107  ### Step 3
0108  Task (EN): Ask about accompanying symptoms.
0109  Other person (DE): Eher stechend, ungefähr 8 von 10. Bei Bewegung wird es schlimmer.
0110  - [2] Haben Sie Fieber oder Erbrechen gehabt? Wie sind Appetit, Stuhlgang und Wasserlassen?
0111  - [1] Haben Sie Fieber?
0112      - why (EN): Good question, but only one of several.
0113  - [1] Was haben Sie gestern gegessen?
0114      - why (EN): Useful later; first the symptoms that guide the urgency.
0115  - [0] Hören Sie auf zu jammern, das geht vorbei.
0116      - why (EN): No empathy; unacceptable.
0117  ### Step 4
0118  Task (EN): Ask the gynaecological question tactfully.
0119  Other person (DE): Fieber hatte ich 38,2. Ich habe zweimal erbrochen und habe keinen Appetit.
0120  - [2] Ich muss Ihnen auch eine persönliche Frage stellen: Wann war Ihre letzte Regelblutung, und könnten Sie schwanger sein?
0121  - [1] Sind Sie schwanger?
0122      - why (EN): Too abrupt; announce the personal question first.
0123  - [0] Wie viele Partner haben Sie?
0124      - why (EN): Not relevant now and intrusive.
0125  ### Step 5
0126  Task (EN): Ask about previous illnesses, operations, medicines and allergies.
0127  Other person (DE): Meine Periode war vor zwei Wochen. Schwanger bin ich nicht.
0128  - [2] Danke. Haben Sie Vorerkrankungen oder frühere Operationen, nehmen Sie regelmäßig Medikamente und gibt es Allergien?
0129  - [1] Sind Sie sonst gesund?
0130      - why (EN): Too general to cover operations, medicines and allergies.
0131  - [0] Dann ist es sicher nichts Gynäkologisches.
0132      - why (EN): A conclusion too early: ectopic pregnancy and ovarian causes remain possible.
0133  ### Step 6
0134  Task (EN): Announce the physical examination.
0135  Other person (DE): Ich hatte keine Operationen. Ich nehme nur die Pille. Allergien habe ich keine.
0136  - [2] Ich möchte Ihren Bauch jetzt vorsichtig untersuchen. Bitte legen Sie sich auf die Liege und entspannen Sie die Bauchdecke. Sagen Sie mir, wenn es wehtut.
0137  - [1] Legen Sie sich hin.
0138      - why (EN): No explanation and no please.
0139  - [0] Ich drücke jetzt fest auf Ihren Bauch.
0140      - why (EN): No consent and no care for a painful abdomen.
0141  ### Step 7
0142  Task (EN): Explain the suspicion and the next steps.
0143  Other person (DE): Autsch! Wenn Sie loslassen, tut es noch mehr weh.
0144  - [2] Danke, das ist eine wichtige Information. Nach Ihren Beschwerden kommt eine Entzündung des Blinddarms infrage. Wir nehmen Blut ab, machen einen Ultraschall, und die Chirurgen schauen sich das ebenfalls an.
0145  - [1] Wir müssen noch Untersuchungen machen.
0146      - why (EN): True but vague; name the suspicion and the tests.
0147  - [0] Das ist ein Blinddarm, Sie müssen sofort operiert werden.
0148      - why (EN): A firm diagnosis and a decision before the tests, with no explanation.
0149  ### Step 8
0150  Task (EN): Respond to the fear and give instructions.
0151  Other person (DE): Muss ich operiert werden? Ich habe Angst.
0152  - [2] Ich verstehe Ihre Sorge. Ob eine Operation nötig ist, entscheiden wir nach den Untersuchungen gemeinsam mit Ihnen. Bitte essen und trinken Sie vorerst nichts. Haben Sie noch Fragen?
0153  - [1] Das sehen wir dann.
0154      - why (EN): No information and no instruction not to eat.
0155  - [0] Das ist eine Routine-OP, da gibt es nichts zu fürchten.
0156      - why (EN): Dismissing the fear instead of answering it.
0157  ### Glossary
0158  - die Bauchschmerzen = abdominal pain / ألم البطن
0159  - der Blinddarm = appendix / الزائدة الدودية
0160  - stechend = stabbing / طاعن (كالطعن)
0161  - krampfartig = cramping / تقلصي
0162  - dumpf = dull / مبهم / ثقيل
0163  - das Erbrechen = vomiting / قيء
0164  - der Appetit = appetite / الشهية
0165  - der Stuhlgang = bowel movement / التبرّز
0166  - das Wasserlassen = urination / التبوّل
0167  - die Regelblutung = period / الدورة الشهرية
0168  - schwanger = pregnant / حامل
0169  - die Bauchdecke = abdominal wall / جدار البطن
0170  - der Ultraschall = ultrasound / الموجات فوق الصوتية
0171  - nüchtern bleiben = to stay nil by mouth / البقاء صائماً
0172  
0173  ## arzt-arzt-pneumonie: Arzt-Arzt-Gespräch: Patientenübergabe bei Pneumonie
0174  Intro (DE): Sie sind Assistenzarzt/-ärztin. Sie stellen dem Oberarzt Dr. Weber Herrn Krause, 72 Jahre, vor. Strukturieren Sie die Übergabe.
0175  ### Step 1
0176  Task (EN): Present the patient in one sentence.
0177  Other person (DE): Guten Morgen. Sie haben mich wegen eines Patienten angerufen. Worum geht es?
0178  - [2] Guten Morgen, Herr Dr. Weber. Ich möchte Ihnen Herrn Krause vorstellen, 72 Jahre alt, der heute mit Fieber, Husten und Atemnot in die Notaufnahme gekommen ist.
0179  - [1] Da ist ein Patient mit Husten.
0180      - why (EN): No name, age or reason for the call.
0181  - [0] Kommen Sie einfach mit, dann sehen Sie es selbst.
0182      - why (EN): A handover is spoken in a structure; do not avoid it.
0183  ### Step 2
0184  Task (EN): Report the history.
0185  Other person (DE): Was berichtet der Patient?
0186  - [2] Seit drei Tagen hat er Husten mit gelblichem Auswurf, Fieber bis 39 Grad und zunehmende Atemnot. Vorerkrankungen sind COPD und Bluthochdruck. Er raucht seit vielen Jahren.
0187  - [1] Er hustet schon länger und fühlt sich schlecht.
0188      - why (EN): Not precise: duration, sputum, fever and risk factors are missing.
0189  - [0] Der Patient erzählt viel, aber das meiste ist nicht wichtig.
0190      - why (EN): A colleague wants the facts, not your opinion of the talk.
0191  ### Step 3
0192  Task (EN): Give the vital signs and the findings.
0193  Other person (DE): Wie sind die Vitalparameter und der klinische Befund?
0194  - [2] Blutdruck 130 zu 80, Puls 105, Temperatur 38,9 Grad, Atemfrequenz 24, Sauerstoffsättigung 89 Prozent unter Raumluft. Über der rechten Lunge hört man feuchte Rasselgeräusche.
0195  - [1] Die Werte sind nicht gut, die Sättigung ist niedrig.
0196      - why (EN): Give the numbers, not an impression.
0197  - [0] Ich habe die Vitalparameter noch nicht gemessen.
0198      - why (EN): Vital signs come first in every patient with shortness of breath.
0199  ### Step 4
0200  Task (EN): Report what you have already arranged.
0201  Other person (DE): Was haben Sie veranlasst?
0202  - [2] Ich habe Blutkulturen abgenommen, ein Labor mit Entzündungswerten veranlasst und ein Röntgenbild des Thorax angefordert. Der Patient bekommt zwei Liter Sauerstoff über die Nasenbrille.
0203  - [1] Ich habe ein paar Untersuchungen angeordnet.
0204      - why (EN): Name them; the consultant needs to know which.
0205  - [0] Ich habe nichts gemacht, bis Sie da sind.
0206      - why (EN): A saturation of 89 per cent needs action now.
0207  ### Step 5
0208  Task (EN): Name the working diagnosis and the differential diagnoses.
0209  Other person (DE): Und woran denken Sie?
0210  - [2] Ich denke an eine ambulant erworbene Pneumonie, differenzialdiagnostisch an eine Exazerbation der COPD oder eine Lungenembolie.
0211  - [1] Ich glaube, er hat eine Lungenentzündung.
0212      - why (EN): Right idea, but no differential diagnosis.
0213  - [0] Es ist definitiv eine Lungenentzündung, weitere Diagnostik ist nicht nötig.
0214      - why (EN): Too certain before the X-ray.
0215  ### Step 6
0216  Task (EN): Propose the next steps.
0217  Other person (DE): Wie geht es weiter?
0218  - [2] Ich schlage vor, nach dem Röntgenbild eine antibiotische Therapie zu beginnen, den Patienten stationär aufzunehmen und die Sauerstoffsättigung engmaschig zu überwachen. Wie sehen Sie das?
0219  - [1] Wir sollten ihm Antibiotika geben.
0220      - why (EN): No admission, no monitoring, and no question to the consultant.
0221  - [0] Ich schicke ihn mit Tabletten nach Hause.
0222      - why (EN): Unsafe with a saturation of 89 per cent.
0223  ### Step 7
0224  Task (EN): Close the conversation professionally.
0225  Other person (DE): Gut. Haben Sie noch Fragen oder etwas, das ich wissen muss?
0226  - [2] Ja: Allergien sind keine bekannt, und die Angehörigen sind informiert. Ich melde mich, sobald das Röntgenbild vorliegt.
0227  - [1] Nein, alles gut.
0228      - why (EN): You miss the chance to confirm what is safety-relevant and the next contact.
0229  - [0] Das war's, tschüss.
0230      - why (EN): Too informal for a colleague of higher rank.
0231  ### Glossary
0232  - die Übergabe = handover / تسليم الحالة
0233  - die Vitalparameter = vital signs / العلامات الحيوية
0234  - die Sauerstoffsättigung = oxygen saturation / تشبّع الأكسجين
0235  - die Blutkulturen = blood cultures / مزارع الدم
0236  - das Röntgenbild des Thorax = chest X-ray / أشعة الصدر
0237  - der Auswurf = sputum / البلغم
0238  - das Rasselgeräusch = crackles / الخراخر
0239  - ambulant erworbene Pneumonie = community-acquired pneumonia / التهاب رئوي مكتسب من المجتمع
0240  - die Exazerbation = exacerbation / التفاقم
0241  - die Differenzialdiagnose = differential diagnosis / التشخيص التفريقي
0242  - stationär aufnehmen = to admit / إدخال إلى المستشفى
0243  - das Procedere = the plan / procedure / خطة المتابعة
0244  - die Nasenbrille = nasal prongs / القنية الأنفية
0245  
