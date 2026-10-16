0001  # German conversation stations: review copy
0002  
0003  Check every German sentence (formal register, idiom, medical wording) and whether the best sentence (score 2) is really best and the weaker ones (1, 0) really weaker.
0004  Return corrections as: `Line 0042 - replace ... with ... because ...`.
0005  
0006  ## anamnese-brustschmerz: Anamnese: Brustschmerzen
0007  Intro (DE): Sie sind Arzt/Ärztin in der Notaufnahme. Herr Becker, 58 Jahre, kommt mit Schmerzen in der Brust. Führen Sie ein Anamnesegespräch.
0008  ### Step 1
0009  Task (EN): Greet the patient, introduce yourself and invite him to tell his story.
0010  Other person (DE): Guten Tag. Ich habe seit etwa einer Stunde Schmerzen in der Brust. Ich mache mir Sorgen.
0011  - [2] Guten Tag, Herr Becker, mein Name ist Dr. Hassan, ich bin heute für Sie zuständig. Ich verstehe, dass Sie sich Sorgen machen. Erzählen Sie mir bitte in Ihren eigenen Worten, was Sie genau spüren.
0012  - [1] Guten Tag, Herr Becker, ich bin Dr. Hassan, der diensthabende Arzt. Wo genau tut es denn weh, und seit wann haben Sie die Beschwerden?
0013      - why (EN): A good introduction, but the questions are narrow and come two at once. First invite the patient to describe it in his own words, then ask specifically.
0014  - [0] Guten Tag, Herr Becker. Wir haben heute viel zu tun, deshalb bitte ich Sie, sich kurz zu fassen und nur die wichtigsten Dinge zu nennen.
0015      - why (EN): Pressure on the patient closes him up; the history is the most important tool in chest pain.
0016  - [0] Hallo, Herr Becker! Das ist bestimmt nur eine Verspannung, das kommt in Ihrem Alter oft vor. Wir schauen kurz drauf, dann können Sie bald wieder nach Hause. Ein Kaffee und etwas Ruhe, mehr braucht es oft nicht.
0017      - why (EN): Reassurance before the facts, and an informal greeting without a name. Chest pain can be a heart attack.
0018  ### Step 2
0019  Task (EN): Ask about the onset and the course.
0020  Other person (DE): Es ist ein starkes Druckgefühl mitten in der Brust. Es strahlt in den linken Arm aus.
0021  - [2] Danke. Wann genau hat der Druck angefangen, und ist er seitdem gleich geblieben, schwächer oder stärker geworden?
0022  - [1] Danke. Seit wann haben Sie den Druck, kommt er immer wieder oder ist er dauernd da, und wie stark ist er auf einer Skala von null bis zehn?
0023      - why (EN): Three questions in a row: the patient will answer only the last one. Ask one thing at a time.
0024  - [0] Das klingt nach einem Herzinfarkt, Herr Becker. Sagen Sie mir bitte, ob Sie schon lange Herzprobleme haben und warum Sie nicht früher gekommen sind.
0025      - why (EN): A diagnosis said aloud frightens and leads the answers, and 'why not earlier' is a reproach.
0026  - [0] Wie lange hast du das schon? Hast du das öfter? Ist es schlimmer geworden?
0027      - why (EN): 'du' instead of 'Sie': in a German consultation the patient is addressed formally.
0028  ### Step 3
0029  Task (EN): Ask whether the pain depends on breathing or posture and where it radiates.
0030  Other person (DE): Vor einer Stunde beim Treppensteigen. Seitdem ist es nicht weggegangen, auch nicht in Ruhe.
0031  - [2] Wird der Schmerz beim tiefen Einatmen oder in einer bestimmten Körperhaltung stärker? Und strahlt er in den Rücken aus oder fühlt er sich reißend an?
0032  - [1] Wird der Schmerz beim Einatmen schlimmer? Haben Sie auch Schmerzen im Rücken, oder nur vorne in der Brust?
0033      - why (EN): A good start, but you miss the posture and the tearing character that point to a pericarditis or an aortic dissection.
0034  - [0] Haben Sie eine Dyspnoe oder Palpitationen, und strahlt die Symptomatik nach dorsal aus, oder besteht eine pleuritische Komponente? Das wäre für die weitere Abklärung wichtig.
0035      - why (EN): Medical jargon with a layperson. Speak plainly: breathing, back, tearing.
0036  - [0] Wo genau ist der Schmerz? Zeigen Sie mir das bitte mit einem Finger und beschreiben Sie mir gleichzeitig, wie es sich anfühlt.
0037      - why (EN): You already know where and how; the questions that separate a heart attack from an embolism, a pericarditis and an aortic dissection are missing.
0038  ### Step 4
0039  Task (EN): Ask about accompanying symptoms.
0040  Other person (DE): Beim Atmen ändert sich nichts. In den Rücken strahlt es nicht aus, es ist wirklich ein Druck.
0041  - [2] Haben Sie dazu Luftnot, Schwitzen, Übelkeit oder Schwindel bemerkt, oder ist Ihnen kurz schwarz vor den Augen geworden?
0042  - [1] Haben Sie außerdem Fieber, Husten oder Auswurf bemerkt, oder war Ihnen in den letzten Tagen übel?
0043      - why (EN): Useful for a lung cause, but with pressure and arm radiation the priority is sweating, nausea, dyspnoea and syncope.
0044  - [0] Ist Ihnen schlecht? Das ist bei Männern in Ihrem Alter ganz normal und meistens harmlos, da müssen wir nicht weiter nachfragen.
0045      - why (EN): It dismisses a key symptom of a heart attack.
0046  - [0] Waren Sie in letzter Zeit im Urlaub, oder haben Sie bei der Arbeit viel Stress gehabt? Stress löst bei vielen Menschen solche Schmerzen aus.
0047      - why (EN): Not the priority in a possible heart attack, and it leads towards a harmless explanation.
0048  ### Step 5
0049  Task (EN): Ask about earlier episodes and previous illnesses.
0050  Other person (DE): Ja, mir ist übel und ich schwitze stark. Atemnot habe ich auch ein bisschen.
0051  - [2] Hatten Sie schon einmal ähnliche Beschwerden, zum Beispiel bei Belastung? Und haben Sie Vorerkrankungen wie Bluthochdruck, Diabetes oder erhöhte Cholesterinwerte?
0052  - [1] Hatten Sie früher schon einmal einen Herzinfarkt, einen Schlaganfall oder eine Operation am Herzen oder an den Gefäßen?
0053      - why (EN): Good, but it misses earlier angina on exertion and the risk factors.
0054  - [0] Warum kommen Sie erst jetzt? Bei solchen Beschwerden hätten Sie schon vor einer Stunde den Notarzt rufen sollen. Jede Minute zählt bei so einem Verdacht, das müssten Sie eigentlich wissen.
0055      - why (EN): A reproach, and it does not help the history.
0056  - [0] Sind Sie sonst eigentlich gesund, oder gibt es noch irgendwelche anderen Dinge, die Sie mir sagen möchten?
0057      - why (EN): Too vague to bring out angina, risk factors or earlier events.
0058  ### Step 6
0059  Task (EN): Ask about medicines (blood thinners too) and allergies.
0060  Other person (DE): Bluthochdruck habe ich seit Jahren, das Cholesterin ist zu hoch. Beim schnellen Gehen hatte ich schon einmal ein Engegefühl, das nach Ruhe wieder weg war. Meine Tabletten nehme ich nicht immer.
0061  - [2] Welche Medikamente nehmen Sie genau, auch Blutverdünner wie ASS oder Marcumar? Und gibt es Allergien oder Unverträglichkeiten, zum Beispiel gegen Aspirin?
0062  - [1] Welche Tabletten nehmen Sie, und wie oft vergessen Sie sie? Haben Sie Allergien gegen Medikamente?
0063      - why (EN): Good, but you do not ask about blood thinners, which decide the treatment.
0064  - [0] Wenn Sie Ihre Tabletten nicht regelmäßig nehmen, dann haben Sie das Problem selbst verursacht, Herr Becker. Das sollten Sie sich für die Zukunft unbedingt merken.
0065      - why (EN): Blaming a patient in an emergency damages trust.
0066  - [0] Nehmen Sie Ihre Medikamente regelmäßig ein? Das muss ich genau wissen, sonst kann ich Ihnen heute nicht helfen.
0067      - why (EN): A threat in disguise; and it asks neither which drugs nor about blood thinners.
0068  ### Step 7
0069  Task (EN): Ask about smoking and the family history.
0070  Other person (DE): Ich nehme Ramipril, Simvastatin und manchmal ein Aspirin. Blutverdünner nehme ich nicht. Allergien habe ich keine. Ich rauche seit 30 Jahren.
0071  - [2] Danke. Wie viele Zigaretten rauchen Sie am Tag, und gab es in Ihrer Familie Herzinfarkte oder Schlaganfälle, vor allem in jüngeren Jahren?
0072  - [1] Und wie sieht es mit Alkohol und Drogen aus? Das frage ich bei allen Patienten, auch wenn es unangenehm ist. Es bleibt selbstverständlich unter uns.
0073      - why (EN): A normal question in a social history, but the smoking amount and the family history come first here.
0074  - [1] Wie viel rauchen Sie pro Tag, und haben Sie schon einmal versucht aufzuhören? Dabei kann ich Ihnen später helfen.
0075      - why (EN): A friendly question, but it skips the family history and moves to counselling during an acute history.
0076  - [0] Rauchen ist die Hauptursache für Ihre Beschwerden. Sie müssen sofort damit aufhören, sonst sterben Sie früh.
0077      - why (EN): A threat and a diagnosis; it frightens a patient who already fears a heart attack.
0078  ### Step 8
0079  Task (EN): Explain the next steps with empathy.
0080  Other person (DE): Etwa eine Schachtel pro Tag. Mein Vater hatte mit 55 einen Herzinfarkt.
0081  - [2] Das sind etwa 30 Packungsjahre. Ich verstehe, dass Sie Angst haben. Wir schreiben jetzt sofort ein EKG und nehmen Blut ab, um einen Herzinfarkt auszuschließen. Sie werden überwacht.
0082  - [1] Ich verstehe Ihre Angst. Wir machen jetzt zuerst ein EKG und danach nehmen wir Blut ab; wie es weitergeht, besprechen wir, sobald die Ergebnisse da sind. Die genaue Dauer kann ich Ihnen im Moment leider nicht sagen.
0083      - why (EN): Empathic, but it does not say why, and it does not say that he will be monitored.
0084  - [0] Das ist bei Ihrer Vorgeschichte nicht gut. Wir müssen jetzt ein paar Untersuchungen machen, und ich kann Ihnen noch nicht sagen, ob Sie heute wieder nach Hause dürfen.
0085      - why (EN): It frightens without explaining anything.
0086  - [0] Gehen Sie bitte nach Hause und kommen Sie morgen früh noch einmal zur Kontrolle, falls die Beschwerden dann noch bestehen.
0087      - why (EN): Dangerous: a possible heart attack needs immediate assessment.
0088  ### Step 9
0089  Task (EN): Summarise and ask for open questions.
0090  Other person (DE): Okay. Muss ich dann im Krankenhaus bleiben?
0091  - [2] Das hängt vom Ergebnis ab, wahrscheinlich bleiben Sie zur Überwachung bei uns. Ich fasse kurz zusammen: Druck in der Brust seit einer Stunde, Ausstrahlung in den linken Arm, Risikofaktoren. Habe ich etwas vergessen?
0092  - [1] Das kann ich noch nicht sagen. Wenn alles gut aussieht, können Sie wahrscheinlich bald nach Hause. Haben Sie sonst noch Fragen an mich? Falls Sie später noch Fragen haben, wenden Sie sich bitte an die Schwester am Empfang.
0093      - why (EN): A promise before the results, and no summary to check that you understood him.
0094  - [0] Das entscheiden nicht Sie, sondern die Oberärzte und die Pflege. Warten Sie bitte hier, wir rufen Sie auf, wenn wir etwas wissen.
0095      - why (EN): It ignores the patient's right to be informed and to take part in the decision.
0096  - [0] Ich fasse zusammen: Sie haben Schmerzen. Ich habe alles verstanden, wir brauchen nichts mehr zu besprechen, vielen Dank für Ihre Zeit.
0097      - why (EN): A summary that says nothing, and a closing without asking whether he has questions.
0098  ### Glossary
0099  - die Brustschmerzen = chest pain / ألم الصدر
0100  - das Druckgefühl = feeling of pressure / إحساس بالضغط
0101  - ausstrahlen = to radiate / ينتشر (الألم)
0102  - reißend (Schmerz) = tearing (pain) / تمزّقي (ألم)
0103  - das Engegefühl = feeling of tightness / إحساس بالضيق
0104  - die Atemnot / die Luftnot = shortness of breath / ضيق التنفس
0105  - die Übelkeit = nausea / غثيان
0106  - schwitzen = to sweat / يتعرّق
0107  - die Vorerkrankungen = previous illnesses / الأمراض السابقة
0108  - der Bluthochdruck = high blood pressure / ارتفاع ضغط الدم
0109  - der Blutverdünner = blood thinner / مميّع الدم
0110  - die Unverträglichkeit = intolerance / عدم تحمّل (دواء/طعام)
0111  - die Packungsjahre = pack-years / سنوات-علبة (التدخين)
0112  - der Herzinfarkt = heart attack / احتشاء عضلة القلب
0113  - Blut abnehmen = to take blood / سحب دم
0114  - ein EKG schreiben = to record an ECG / عمل تخطيط قلب
0115  - überwachen = to monitor / يراقب
0116  
0117  ## anamnese-bauchschmerz: Anamnese: Bauchschmerzen
0118  Intro (DE): Sie sind Arzt/Ärztin in der Notaufnahme. Frau Schneider, 34 Jahre, hat seit gestern Abend Bauchschmerzen. Führen Sie ein Anamnesegespräch.
0119  ### Step 1
0120  Task (EN): Greet the patient and open the conversation openly.
0121  Other person (DE): Guten Tag. Ich habe seit gestern Abend starke Bauchschmerzen und mir ist schlecht.
0122  - [2] Guten Tag, Frau Schneider, ich bin Dr. Hassan und kümmere mich heute um Sie. Das tut mir leid. Beschreiben Sie mir bitte, wo Sie die Schmerzen haben und wie sie sich anfühlen.
0123  - [1] Guten Tag, Frau Schneider, ich bin Dr. Hassan. Seit gestern Abend, sagen Sie? Wo genau haben Sie die Schmerzen, und haben Sie schon etwas dagegen genommen? Das hilft mir bei der Einschätzung.
0124      - why (EN): Fine, but the questions are narrow and two at once; an open invitation first.
0125  - [0] Das ist wahrscheinlich nur eine Magenverstimmung, Frau Schneider. Das haben viele junge Frauen, ein Tee und etwas Ruhe helfen meistens.
0126      - why (EN): A conclusion and a reassurance before the history.
0127  - [0] Hallo, Frau Schneider. Ich habe leider nur wenig Zeit. Zeigen Sie mir kurz, wo es wehtut, dann sehen wir weiter.
0128      - why (EN): Pressure and no introduction.
0129  ### Step 2
0130  Task (EN): Ask about the kind and the strength of the pain.
0131  Other person (DE): Angefangen hat es um den Nabel herum, jetzt ist der Schmerz unten rechts.
0132  - [2] Wie würden Sie den Schmerz beschreiben, eher stechend, krampfartig oder dumpf? Und wie stark ist er auf einer Skala von null bis zehn?
0133  - [1] Ist der Schmerz eher stechend oder krampfartig? Und kommt er in Wellen, oder ist er die ganze Zeit gleich stark da?
0134      - why (EN): Good, but you do not get a number for the strength.
0135  - [0] Das klingt typisch nach einer Blinddarmentzündung. Hatten Sie schon einmal eine Blinddarmoperation, oder kennen Sie die Symptome? Das ist ja offensichtlich.
0136      - why (EN): A diagnosis said aloud leads the patient's answers.
0137  - [0] Wie stark tut es weh? Ist es schlimm? Ist es sehr schlimm? Können Sie es aushalten, oder ist es nicht auszuhalten?
0138      - why (EN): Vague repeated questions; ask for the kind and a number.
0139  ### Step 3
0140  Task (EN): Ask about accompanying symptoms.
0141  Other person (DE): Eher stechend, ungefähr 8 von 10. Bei Bewegung wird es schlimmer.
0142  - [2] Haben Sie Fieber oder Erbrechen gehabt? Wie sind Appetit, Stuhlgang und Wasserlassen, und gab es Durchfall oder Blut im Stuhl?
0143  - [1] Was haben Sie gestern gegessen, und haben andere in Ihrer Familie ähnliche Beschwerden, zum Beispiel Durchfall oder Erbrechen?
0144      - why (EN): Useful for a gastroenteritis, but first the symptoms that decide the urgency.
0145  - [1] Haben Sie Fieber gehabt oder sich übergeben müssen? Sind Sie in den letzten Tagen schon einmal beim Arzt gewesen?
0146      - why (EN): Two symptoms only; appetite, bowels and urine are missing.
0147  - [0] Hören Sie bitte auf zu jammern, Frau Schneider. Antworten Sie nur auf meine Fragen, sonst dauert alles noch viel länger.
0148      - why (EN): No empathy for a patient in pain; unacceptable.
0149  ### Step 4
0150  Task (EN): Ask the gynaecological question tactfully.
0151  Other person (DE): Fieber hatte ich 38,2. Ich habe zweimal erbrochen und habe keinen Appetit.
0152  - [2] Ich muss Ihnen auch eine persönliche Frage stellen: Wann war Ihre letzte Regelblutung, und besteht die Möglichkeit, dass Sie schwanger sind?
0153  - [1] Wann hatten Sie Ihre letzte Periode? Ich frage das bei allen Frauen im gebärfähigen Alter, auch wenn es manchmal peinlich ist. Das gehört einfach zur Routine bei uns.
0154      - why (EN): Good, but it does not ask about a possible pregnancy, and 'embarrassing' makes it embarrassing.
0155  - [0] Sind Sie schwanger, oder haben Sie einen festen Freund, mit dem Sie ungeschützten Geschlechtsverkehr hatten?
0156      - why (EN): Intrusive and judging; ask about the period and a possible pregnancy.
0157  - [0] Bei Ihnen kommt eher nichts Gynäkologisches in Frage, deshalb brauche ich die Frage nach der Regel nicht zu stellen.
0158      - why (EN): Ectopic pregnancy and ovarian causes must be excluded in every woman with lower abdominal pain.
0159  ### Step 5
0160  Task (EN): Ask about previous illnesses, operations, medicines and allergies.
0161  Other person (DE): Meine Periode war vor zwei Wochen. Schwanger bin ich nicht.
0162  - [2] Danke. Haben Sie Vorerkrankungen oder frühere Operationen, nehmen Sie regelmäßig Medikamente ein, und gibt es Allergien, besonders gegen Schmerzmittel?
0163  - [1] Danke. Sind Sie sonst gesund, und hatten Sie schon einmal eine Bauchoperation oder Probleme mit dem Darm oder der Gallenblase? Das hilft mir bei der Einordnung der Beschwerden.
0164      - why (EN): Good, but medicines and allergies are missing, and you will need them for the pain treatment.
0165  - [0] Dann ist es sicher nichts Gynäkologisches, und wir können uns ganz auf den Magen und den Darm konzentrieren, einverstanden?
0166      - why (EN): A conclusion too early, and the question is not asked.
0167  - [0] Nehmen Sie Tabletten? Sie sehen eigentlich gesund aus, deshalb muss ich nicht alles bis ins Detail wissen.
0168      - why (EN): Skipping the history because of how the patient looks.
0169  ### Step 6
0170  Task (EN): Announce the physical examination.
0171  Other person (DE): Ich hatte keine Operationen. Ich nehme nur die Pille. Allergien habe ich keine.
0172  - [2] Ich möchte jetzt Ihren Bauch vorsichtig untersuchen. Bitte legen Sie sich auf die Liege und entspannen Sie die Bauchdecke. Sagen Sie mir sofort, wenn es wehtut.
0173  - [1] Ich werde jetzt Ihren Bauch abtasten. Legen Sie sich bitte auf die Liege, es dauert nur eine Minute.
0174      - why (EN): Polite, but you do not ask her to relax the abdominal wall or to tell you when it hurts.
0175  - [0] Legen Sie sich hin, ich drücke jetzt fest auf Ihren Bauch, damit ich sehe, ob es wehtut. Das muss leider sein.
0176      - why (EN): No consent and no care for a painful abdomen.
0177  - [0] Ich untersuche Sie jetzt kurz. Machen Sie sich bitte frei und legen Sie sich hin, die Schwester bleibt nicht dabei. Das geht dann für alle Beteiligten deutlich schneller.
0178      - why (EN): No explanation, no chaperone offered, and more exposure than needed.
0179  ### Step 7
0180  Task (EN): Explain the suspicion and the next steps.
0181  Other person (DE): Autsch! Wenn Sie loslassen, tut es noch mehr weh.
0182  - [2] Danke, das ist wichtig. Nach Ihren Beschwerden kommt eine Entzündung des Blinddarms in Frage. Wir nehmen Blut ab, machen einen Ultraschall, und die Chirurgen sehen sich das an.
0183  - [1] Danke, das war hilfreich. Es könnte der Blinddarm sein, aber sicher ist das noch nicht. Wir müssen noch einige Untersuchungen machen. Wie lange das dauert, kann ich Ihnen noch nicht sagen.
0184      - why (EN): Honest, but it does not name the tests, so the patient cannot follow.
0185  - [0] Das ist ein Blinddarm, Frau Schneider. Sie müssen heute noch operiert werden, die Chirurgen werden Ihnen alles Weitere erklären.
0186      - why (EN): A firm diagnosis and a decision before the tests, with no explanation.
0187  - [0] Das ist ein typisches Zeichen, aber ich möchte Ihnen nichts sagen, bevor die Ergebnisse da sind. Warten Sie bitte einfach ab.
0188      - why (EN): Withholding information from an anxious patient.
0189  ### Step 8
0190  Task (EN): Respond to the request for pain relief.
0191  Other person (DE): Die Schmerzen sind kaum auszuhalten. Kann ich bitte etwas dagegen bekommen?
0192  - [2] Ja, natürlich. Sie bekommen jetzt ein Schmerzmittel über die Vene, das verschleiert die Diagnose nicht. Haben Sie eine Unverträglichkeit gegen Schmerzmittel?
0193  - [1] Ja, ich gebe Ihnen gleich etwas. Bitte sagen Sie mir kurz, wie stark der Schmerz jetzt auf der Skala von null bis zehn ist.
0194      - why (EN): You offer relief but delay it, and the allergy check is missing.
0195  - [0] Schmerzmittel gebe ich erst nach der Diagnose, sonst verfälscht es die Untersuchung. Bitte halten Sie noch ein bisschen durch. Das ist bei uns die übliche Regel.
0196      - why (EN): Outdated: pain relief does not hide the diagnosis in modern practice and a patient in pain must not wait.
0197  - [0] Das ist nicht so schlimm, wie Sie denken. Atmen Sie ruhig durch, dann geht der Schmerz von allein zurück.
0198      - why (EN): It dismisses a patient in severe pain.
0199  ### Step 9
0200  Task (EN): Respond to the fear, ask about the last meal and give instructions.
0201  Other person (DE): Muss ich operiert werden? Ich habe Angst.
0202  - [2] Ich verstehe Ihre Sorge. Ob operiert werden muss, entscheiden wir nach den Untersuchungen gemeinsam mit Ihnen. Wann haben Sie zuletzt gegessen oder getrunken? Bitte bleiben Sie jetzt nüchtern.
0203  - [1] Ich verstehe, dass Sie Angst haben. Die Operation ist heute ein Routineeingriff mit wenigen Risiken. Bitte essen Sie vorerst nichts mehr. Falls Sie noch Fragen zur Narkose haben, beantworte ich sie später gern.
0204      - why (EN): Reassuring, but you do not ask when she last ate, which matters for the anaesthetic.
0205  - [0] Davor brauchen Sie keine Angst zu haben, das machen wir jeden Tag, und Sie sind ja noch jung und gesund.
0206      - why (EN): Dismissing the fear instead of answering it.
0207  - [0] Das sehen wir dann, Frau Schneider. Warten Sie einfach hier auf der Liege und essen Sie ruhig etwas, wenn Sie Hunger haben.
0208      - why (EN): Wrong: she must stay nil by mouth before a possible operation.
0209  ### Glossary
0210  - die Bauchschmerzen = abdominal pain / ألم البطن
0211  - der Blinddarm = appendix / الزائدة الدودية
0212  - stechend = stabbing / طاعن (كالطعن)
0213  - krampfartig = cramping / تقلصي
0214  - dumpf = dull / مبهم / ثقيل
0215  - das Erbrechen = vomiting / قيء
0216  - der Appetit = appetite / الشهية
0217  - der Stuhlgang = bowel movement / التبرّز
0218  - das Wasserlassen = urination / التبوّل
0219  - die Regelblutung = period / الدورة الشهرية
0220  - schwanger = pregnant / حامل
0221  - die Bauchdecke = abdominal wall / جدار البطن
0222  - abtasten = to palpate / يجسّ
0223  - der Ultraschall = ultrasound / الموجات فوق الصوتية
0224  - das Schmerzmittel = painkiller / مسكّن
0225  - nüchtern bleiben = to stay nil by mouth / البقاء صائماً
0226  
0227  ## arzt-arzt-pneumonie: Arzt-Arzt-Gespräch: Patientenübergabe bei Pneumonie
0228  Intro (DE): Sie sind Assistenzarzt/-ärztin. Sie stellen dem Oberarzt Dr. Weber Herrn Krause, 72 Jahre, vor. In vielen deutschen Krankenhäusern folgt die Übergabe dem Schema ISBAR: Sie sehen den Abschnitt bei jedem Schritt. Strukturieren Sie Ihre Übergabe entsprechend.
0229  ### Step 1
0230  Task (EN): Present yourself and the patient in two sentences.
0231  Other person (DE): Guten Morgen. Sie haben mich wegen eines Patienten angerufen. Worum geht es?
0232  - [2] Guten Morgen, Herr Dr. Weber, hier Dr. Hassan aus der Notaufnahme. Ich möchte Ihnen Herrn Krause vorstellen, 72 Jahre alt, der heute mit Fieber, Husten und zunehmender Atemnot gekommen ist.
0233  - [1] Guten Morgen, Dr. Weber. Ich rufe wegen Herrn Krause an, einem älteren Herrn mit einer Lungenerkrankung, der mir nicht gut gefällt. Genaueres weiß ich selbst noch nicht, aber ich wollte Sie vorab informieren.
0234      - why (EN): No name of the caller, no age and no reason: the situation is not named.
0235  - [0] Guten Morgen. Ich hätte gern, dass Sie sofort herunterkommen, der Patient ist ein Notfall, und ich weiß nicht weiter.
0236      - why (EN): No identification and no situation; the consultant cannot judge the urgency.
0237  - [0] Hallo Herr Weber, ich bin's. Du weißt schon, der Mann mit dem Husten, den du gestern schon einmal gesehen hast.
0238      - why (EN): 'du', no title and no data: too informal for a senior colleague.
0239  ### Step 2
0240  Task (EN): Report the history, the medicines and the allergies.
0241  Other person (DE): Was berichtet der Patient?
0242  - [2] Seit drei Tagen Husten mit gelblichem Auswurf, Fieber bis 39 Grad und zunehmende Atemnot. Vorerkrankungen: COPD und Bluthochdruck. Medikamente: Tiotropium, Ramipril, Salbutamol bei Bedarf. Keine bekannten Allergien.
0243  - [1] Er hustet seit drei Tagen und hat hohes Fieber. Er ist COPD-Patient und raucht, mehr Details habe ich noch nicht erfragt.
0244      - why (EN): Honest, but medicines and allergies are missing.
0245  - [0] Er erzählt sehr viel über seine Familie und seine Rente, das meiste ist für den Fall nicht wichtig, deshalb fasse ich es nicht zusammen. Ich fasse mich deshalb kurz und nenne Ihnen nur das, was ich für wichtig halte.
0246      - why (EN): A colleague wants the facts, not your opinion of the talk.
0247  - [0] Er hat eine Pneumonie, das ist offensichtlich, er hustet ja ständig, und mehr müssen Sie aus der Anamnese nicht wissen.
0248      - why (EN): A diagnosis instead of the history.
0249  ### Step 3
0250  Task (EN): Give the vital signs and the findings.
0251  Other person (DE): Wie sind die Vitalparameter und der klinische Befund?
0252  - [2] Blutdruck 130 zu 80, Puls 105, Temperatur 38,9 Grad, Atemfrequenz 24, Sauerstoffsättigung 89 Prozent unter Raumluft. Über der rechten Lunge hört man feuchte Rasselgeräusche.
0253  - [1] Der Blutdruck ist in Ordnung, der Puls ist etwas schnell, das Fieber ist hoch, und die Sättigung liegt unter neunzig Prozent.
0254      - why (EN): Impressions and one number; give all the values with their numbers.
0255  - [0] Die Vitalparameter habe ich noch nicht vollständig gemessen, die Pflege hat nur die Temperatur genommen. Die Lunge habe ich noch nicht abgehört.
0256      - why (EN): Vital signs come first in every patient with shortness of breath.
0257  - [0] Alles im Normbereich, bis auf ein bisschen Fieber. Ich denke, die Sättigung ist ein Messfehler, weil der Patient so unruhig ist. Der Patient wirkt dabei insgesamt ruhig.
0258      - why (EN): Explaining away a low saturation is dangerous.
0259  ### Step 4
0260  Task (EN): Report what you have already arranged.
0261  Other person (DE): Was haben Sie veranlasst?
0262  - [2] Ich habe Blutkulturen abgenommen, Entzündungswerte veranlasst, wegen der COPD eine Blutgasanalyse gemacht und ein Röntgenbild des Thorax angefordert. Er bekommt zwei Liter Sauerstoff über die Nasenbrille.
0263  - [1] Ich habe Blut abgenommen, ein Röntgenbild des Thorax angefordert und dem Patienten Sauerstoff gegeben, ohne dass ich die Menge genau notiert habe. Die genaue Menge und die Uhrzeit trage ich später in die Kurve ein.
0264      - why (EN): No blood gas analysis in a COPD patient with a saturation of 89 per cent, and the oxygen dose is not stated.
0265  - [0] Ich habe zunächst nichts angeordnet, weil ich auf Ihre Entscheidung warten wollte. Die Sättigung beobachten wir erst einmal.
0266      - why (EN): A saturation of 89 per cent needs action now.
0267  - [0] Ich habe ein CT des Kopfes und ein Belastungs-EKG angefordert, außerdem einen Termin beim Lungenfacharzt in einer Woche.
0268      - why (EN): Tests that do not answer the question of an acute lung disease.
0269  ### Step 5
0270  Task (EN): Name the working diagnosis, the severity and the differential diagnoses.
0271  Other person (DE): Und woran denken Sie?
0272  - [2] Ich denke an eine ambulant erworbene Pneumonie, CRB-65 gleich 1 wegen des Alters. Differenzialdiagnostisch: Exazerbation der COPD, Herzinsuffizienz mit Lungenödem oder Lungenembolie.
0273  - [1] Ich denke an eine Lungenentzündung, vielleicht auch an eine akute Verschlechterung der COPD, aber das Röntgenbild muss es zeigen.
0274      - why (EN): Right idea, but no severity score and too short a list of differential diagnoses.
0275  - [0] Es ist definitiv eine Lungenentzündung, weitere Differenzialdiagnosen sind bei diesem Befund nicht nötig, und ein Röntgenbild brauchen wir kaum.
0276      - why (EN): Too certain before the X-ray.
0277  - [0] Ich denke an Tuberkulose, weil er so lange hustet, und an einen Lungenkrebs, der Patient raucht ja seit Jahrzehnten. Beides sollten wir meiner Meinung nach zuerst ausschließen.
0278      - why (EN): Unfocused: the history is three days with fever, which points to an acute infection.
0279  ### Step 6
0280  Task (EN): Propose the next steps.
0281  Other person (DE): Wie geht es weiter?
0282  - [2] Ich schlage vor, sofort nach Bestätigung im Röntgenbild mit Antibiotika zu beginnen, ihn stationär aufzunehmen und Sättigung und Blutgase engmaschig zu kontrollieren. Einverstanden?
0283  - [1] Ich würde ihn stationär aufnehmen und Antibiotika geben, sobald das Röntgenbild fertig ist und Sie das so sehen.
0284      - why (EN): The plan is right, but the antibiotic is made dependent on a further agreement, which delays it, and the monitoring is not named.
0285  - [0] Ich würde zuerst die Blutkulturen abwarten und erst danach ein Antibiotikum geben, damit wir den Erreger sicher kennen. Das ist leitliniengerecht und gibt uns die größte Sicherheit bei der Wahl des Medikaments.
0286      - why (EN): The cultures are taken before, but the antibiotic must not wait for their result.
0287  - [0] Ich schicke ihn mit einem Antibiotikum und Hustensaft nach Hause und bestelle ihn in drei Tagen zur Kontrolle ein.
0288      - why (EN): Unsafe with a saturation of 89 per cent in a COPD patient.
0289  ### Step 7
0290  Task (EN): Close the conversation professionally.
0291  Other person (DE): Gut. Haben Sie noch Fragen oder etwas, das ich wissen muss?
0292  - [2] Eine Rückfrage: Möchten Sie ihn selbst ansehen, bevor wir ihn verlegen? Die Angehörigen sind informiert, und ich melde mich, sobald das Röntgenbild und die Blutgase vorliegen.
0293  - [1] Nein, ich glaube, das war alles. Wenn etwas ist, rufe ich Sie wieder an, sonst sehen wir uns bei der Visite.
0294      - why (EN): Polite, but it does not name the next contact or confirm what was agreed.
0295  - [0] Das war's, tschüss! Ich muss jetzt zum nächsten Patienten, melden Sie sich, wenn Sie etwas brauchen.
0296      - why (EN): Too informal for a colleague of higher rank.
0297  - [0] Doch, eine Sache: Könnten Sie die Dokumentation und die Aufnahme für mich übernehmen? Ich habe heute leider keine Zeit dafür. Ich bin heute leider mit vielen anderen Aufgaben beschäftigt.
0298      - why (EN): Shifting your own tasks onto a senior colleague.
0299  ### Glossary
0300  - die Übergabe = handover / تسليم الحالة
0301  - ISBAR = structured handover scheme (identification, situation, observation, history, recommendation/query) / مخطط منظّم لتسليم الحالة (التعريف، الموقف، الملاحظة، التاريخ، التوصية/الاستفسار)
0302  - der Oberarzt = senior physician / الطبيب الأقدم
0303  - die Vitalparameter = vital signs / العلامات الحيوية
0304  - die Sauerstoffsättigung = oxygen saturation / تشبّع الأكسجين
0305  - die Blutgasanalyse (BGA) = blood gas analysis / تحليل غازات الدم
0306  - die Blutkulturen = blood cultures / مزارع الدم
0307  - das Röntgenbild des Thorax = chest X-ray / أشعة الصدر
0308  - der Auswurf = sputum / البلغم
0309  - das Rasselgeräusch = crackles / الخراخر
0310  - ambulant erworbene Pneumonie = community-acquired pneumonia / التهاب رئوي مكتسب من المجتمع
0311  - der CRB-65-Wert = CRB-65 score / درجة CRB-65 لشدة الالتهاب الرئوي
0312  - die Exazerbation = exacerbation / التفاقم
0313  - die Herzinsuffizienz = heart failure / قصور القلب
0314  - das Lungenödem = pulmonary oedema / الوذمة الرئوية
0315  - die Lungenembolie = pulmonary embolism / الانصمام الرئوي
0316  - die Differenzialdiagnose = differential diagnosis / التشخيص التفريقي
0317  - stationär aufnehmen = to admit / إدخال إلى المستشفى
0318  - verlegen = to transfer / ينقل (إلى قسم آخر)
0319  - die Nasenbrille = nasal prongs / القنية الأنفية
0320  
