// Starter questions for the tutor, in the interface language (the tutor answers in the language of the question).
import type { AnswerMode, Lang } from '../api/types'

export const EXAMPLES: Record<Lang, string[]> = {
  en: ['What is the first-line treatment for anaphylaxis?', 'Explain the pathophysiology of diabetic ketoacidosis', 'Compare CURB-65 and PSI for pneumonia severity', 'What are the causes of acute pancreatitis?'],
  ar: ['ما هو العلاج الأولي للتأق (الصدمة التحسسية)؟', 'اشرح الفيزيولوجيا المرضية للحماض الكيتوني السكري', 'قارن بين مقياسي CURB-65 وPSI لتقدير شدة الالتهاب الرئوي', 'ما هي أسباب التهاب البنكرياس الحاد؟'],
  ru: ['Какова терапия первой линии при анафилаксии?', 'Объясните патофизиологию диабетического кетоацидоза', 'Сравните шкалы CURB-65 и PSI для оценки тяжести пневмонии', 'Каковы причины острого панкреатита?'],
  de: ['Was ist die Erstlinientherapie bei Anaphylaxie?', 'Erklären Sie die Pathophysiologie der diabetischen Ketoazidose', 'Vergleichen Sie CURB-65 und PSI zur Einschätzung der Pneumonie-Schwere', 'Was sind die Ursachen einer akuten Pankreatitis?'],
}

type ModeExamples = Partial<Record<AnswerMode, string[]>>

export const MODE_EXAMPLES: Record<Lang, ModeExamples> = {
  en: {
    disease: ['Heart failure', 'Rheumatoid arthritis', 'Diabetic ketoacidosis'],
    pharmacology: ['Amiodarone: mechanism, adverse effects and interactions', 'Antibiotics active against Pseudomonas'],
    clinical_case: ['A 58-year-old man presents with crushing chest pain radiating to the left arm and sweating for 40 minutes.'],
    emergency: ['Management of anaphylaxis', 'ABCDE assessment of an unresponsive patient'],
    oral_exam: ['Nephrotic syndrome', 'Thyrotoxicosis'],
    osce: ['Chest pain history-taking station with a marking checklist'],
    lab_interpretation: ['Hb 9.1 g/dL, MCV 68 fL, ferritin 6 ng/mL'],
    evidence_based_medicine: ['SGLT2 inhibitors in heart failure: what do the trials show?'],
    mind_map: ['Heart failure', 'Classes of antihypertensives'],
    active_recall: ['10 MCQs on cardiology', 'Flashcards on the cranial nerves'],
  },
  ar: {
    disease: ['قصور القلب', 'التهاب المفاصل الروماتويدي', 'الحماض الكيتوني السكري'],
    pharmacology: ['الأميودارون: آلية العمل والآثار الجانبية والتداخلات', 'المضادات الحيوية الفعّالة ضد الزائفة الزنجارية'],
    clinical_case: ['رجل عمره 58 عاماً يأتي بألم صدري ساحق ينتشر إلى الذراع اليسرى مع تعرّق منذ 40 دقيقة.'],
    emergency: ['تدبير التأق (الصدمة التحسسية)', 'تقييم ABCDE لمريض فاقد الاستجابة'],
    oral_exam: ['المتلازمة الكلوانية', 'التسمم الدرقي'],
    osce: ['محطة أخذ تاريخ لألم الصدر مع قائمة تقييم'],
    lab_interpretation: ['Hb 9.1 g/dL، MCV 68 fL، الفريتين 6 ng/mL'],
    evidence_based_medicine: ['مثبطات SGLT2 في قصور القلب: ماذا تُظهر الدراسات؟'],
    mind_map: ['قصور القلب', 'أصناف أدوية ارتفاع ضغط الدم'],
    active_recall: ['10 أسئلة اختيار من متعدد في أمراض القلب', 'بطاقات عن الأعصاب القحفية'],
  },
  ru: {
    disease: ['Сердечная недостаточность', 'Ревматоидный артрит', 'Диабетический кетоацидоз'],
    pharmacology: ['Амиодарон: механизм действия, побочные эффекты и взаимодействия', 'Антибиотики, активные в отношении Pseudomonas'],
    clinical_case: ['Мужчина 58 лет поступил с давящей болью в груди с иррадиацией в левую руку и потливостью в течение 40 минут.'],
    emergency: ['Тактика при анафилаксии', 'Оценка по схеме ABCDE пациента без сознания'],
    oral_exam: ['Нефротический синдром', 'Тиреотоксикоз'],
    osce: ['Станция сбора анамнеза при боли в груди с чек-листом оценки'],
    lab_interpretation: ['Hb 9,1 г/дл, MCV 68 фл, ферритин 6 нг/мл'],
    evidence_based_medicine: ['Ингибиторы SGLT2 при сердечной недостаточности: что показывают исследования?'],
    mind_map: ['Сердечная недостаточность', 'Классы антигипертензивных препаратов'],
    active_recall: ['10 тестов по кардиологии', 'Карточки по черепным нервам'],
  },
  de: {
    disease: ['Herzinsuffizienz', 'Rheumatoide Arthritis', 'Diabetische Ketoazidose'],
    pharmacology: ['Amiodaron: Wirkmechanismus, Nebenwirkungen und Wechselwirkungen', 'Antibiotika mit Wirkung gegen Pseudomonas'],
    clinical_case: ['Ein 58-jähriger Mann stellt sich mit erdrückenden Brustschmerzen vor, die seit 40 Minuten in den linken Arm ausstrahlen, mit Schwitzen.'],
    emergency: ['Management der Anaphylaxie', 'ABCDE-Beurteilung eines nicht ansprechbaren Patienten'],
    oral_exam: ['Nephrotisches Syndrom', 'Thyreotoxikose'],
    osce: ['Anamnese-Station bei Brustschmerz mit Bewertungscheckliste'],
    lab_interpretation: ['Hb 9,1 g/dl, MCV 68 fl, Ferritin 6 ng/ml'],
    evidence_based_medicine: ['SGLT2-Hemmer bei Herzinsuffizienz: Was zeigen die Studien?'],
    mind_map: ['Herzinsuffizienz', 'Klassen der Antihypertensiva'],
    active_recall: ['10 MCQs zur Kardiologie', 'Karteikarten zu den Hirnnerven'],
  },
}
