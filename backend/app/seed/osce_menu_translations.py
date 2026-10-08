"""Hand-written Arabic, Russian and German for the OSCE choice menus (app/seed/osce_menus.py).

A machine translation of these lines mixed up medical terms (a "12-lead ECG" became "12 catheters"), so they are written by hand and shipped as curated
entries. `python -m app.seed.osce_menu_translations` writes them into `app/seed/translations/<lang>.json` after the same checks every translation passes
(numbers, doses and dates unchanged, the right script). Keys: `<option id>` is the option text, `<id>.r` its reply, `<id>.w` its explanation;
`g:<group title>` a group heading; `c:<group id>` a conclusion heading and `<group id>.<option id>` / `<group id>.<option id>.w` its options.

Like all study material they have had no physician review (docs/REVIEW.md).
"""

from __future__ import annotations

# station title -> key -> (Arabic, Russian, German)
TR: dict[str, dict[str, tuple[str, str, str]]] = {}

TR["Chest tightness on exertion — focused history"] = {
    "g:Opening": ("البداية", "Начало", "Beginn"),
    "g:The chest pain": ("ألم الصدر", "Боль в груди", "Der Brustschmerz"),
    "g:Background": ("الخلفية المرضية", "Анамнез", "Hintergrund"),
    "g:Closing": ("الختام", "Завершение", "Abschluss"),
    "o1": ("مرحباً، أنا الدكتور علي. هل يمكنك تأكيد اسمك وتاريخ ميلادك، وهل يناسبك أن أطرح عليك بعض الأسئلة؟", "Здравствуйте, я доктор Али. Подтвердите, пожалуйста, ваше имя и дату рождения. Можно задать вам несколько вопросов?", "Guten Tag, ich bin Dr. Ali. Können Sie bitte Ihren Namen und Ihr Geburtsdatum bestätigen, und ist es in Ordnung, wenn ich Ihnen ein paar Fragen stelle?"),
    "o1.r": ("نعم بالطبع، تفضّل يا دكتور.", "Да, конечно. Спрашивайте, доктор.", "Ja, natürlich. Fragen Sie ruhig, Herr Doktor."),
    "o2": ("أخبرني بكلماتك أنت ما الذي جاء بك اليوم.", "Расскажите своими словами, что привело вас сегодня.", "Erzählen Sie mir mit Ihren eigenen Worten, was Sie heute hergeführt hat."),
    "o2.r": ("هذا الأمر في صدري. يزعجني منذ بضعة أسابيع وأراد طبيبي أن يتم فحصه.", "Это что-то в груди. Беспокоит уже несколько недель, и мой врач хотел, чтобы это проверили.", "Es geht um meine Brust. Das macht mir seit ein paar Wochen Beschwerden und mein Hausarzt wollte, dass man es untersucht."),
    "p1": ("هل يمكنك وصف الألم؟ كيف هو؟", "Можете описать боль? Какая она?", "Können Sie den Schmerz beschreiben? Wie fühlt er sich an?"),
    "p2": ("متى بدأ، وكيف تغيّر منذ ذلك الحين؟", "Когда это началось и как менялось с тех пор?", "Wann hat es angefangen und wie hat es sich seitdem verändert?"),
    "p3": ("هل ينتشر الألم إلى مكان آخر، مثل الذراع أو الفك أو الرقبة؟", "Отдаёт ли боль куда-нибудь, например в руку, челюсть или шею?", "Strahlt der Schmerz irgendwohin aus, zum Beispiel in den Arm, den Kiefer oder den Hals?"),
    "p4": ("ما شدته من عشرة؟", "Насколько она сильная по шкале от одного до десяти?", "Wie stark ist er auf einer Skala von eins bis zehn?"),
    "p5": ("ما الذي يسببه وما الذي يخفّفه، وهل يأتي وأنت في حالة راحة؟", "Что её вызывает, что облегчает, и бывает ли она в покое?", "Was löst ihn aus, was lindert ihn, und tritt er auch in Ruhe auf?"),
    "p6": ("هل يصاحبه تعرّق أو غثيان أو ضيق تنفس أو إغماء؟", "Бывает ли при этом потливость, тошнота, одышка или обмороки?", "Haben Sie dabei Schwitzen, Übelkeit, Atemnot oder Ohnmachtsanfälle?"),
    "p7": ("هل لديك سعال أو حمى أو تورّم في الساقين، أو ألم عند الشهيق أو عند تغيير وضعيتك؟", "Есть ли кашель, температура, отёки ног или боль при вдохе и при перемене положения?", "Haben Sie Husten, Fieber, geschwollene Beine oder Schmerzen beim Einatmen oder beim Lagewechsel?"),
    "p8": ("هل يزداد الألم عند الضغط على جدار صدرك؟", "Усиливается ли боль при надавливании на грудную стенку?", "Wird der Schmerz schlimmer, wenn man auf Ihre Brustwand drückt?"),
    "p8.r": ("لا، الضغط عليه لا يغيّر شيئاً.", "Нет, надавливание ничего не меняет.", "Nein, Druck darauf ändert nichts."),
    "p8.w": ("سؤال معقول لكن قيمته ضعيفة مقارنة بالأسئلة التي تفرّق بين ألم القلب وغيره، والوقت محدود.", "Вопрос разумный, но малоинформативный по сравнению с вопросами, которые отличают сердечную боль от других причин, а время ограничено.", "Eine vernünftige Frage, aber im Vergleich zu den Fragen, die kardialen Schmerz von anderen Ursachen trennen, wenig ergiebig; die Zeit ist begrenzt."),
    "b1": ("هل لديك أمراض مزمنة مثل ارتفاع ضغط الدم أو الكوليسترول أو السكري؟ وهل أجريت عمليات؟", "Есть ли у вас хронические заболевания, например высокое давление, высокий холестерин или диабет? Были ли операции?", "Haben Sie Vorerkrankungen wie Bluthochdruck, hohe Cholesterinwerte oder Diabetes? Wurden Sie schon einmal operiert?"),
    "b2": ("ما الأدوية التي تتناولها، وهل لديك حساسية من أي دواء؟", "Какие лекарства вы принимаете, и есть ли у вас аллергия?", "Welche Medikamente nehmen Sie, und haben Sie Allergien?"),
    "b3": ("هل يوجد مرض في القلب في عائلتك؟", "Были ли в вашей семье заболевания сердца?", "Gibt es in Ihrer Familie Herzerkrankungen?"),
    "b4": ("هل تدخّن أو تشرب الكحول؟ وما عملك؟", "Курите ли вы, употребляете ли алкоголь? Кем вы работаете?", "Rauchen Sie oder trinken Sie Alkohol? Was ist Ihr Beruf?"),
    "b5": ("ما الذي يقلقك أكثر، وماذا كنت تأمل أن أفعله لك اليوم؟", "Что вас беспокоит больше всего и чего вы ждали от меня сегодня?", "Was beunruhigt Sie am meisten, und was haben Sie sich von mir heute erhofft?"),
    "b6": ("هل سافرت إلى الخارج مؤخراً؟", "Выезжали ли вы недавно за границу?", "Waren Sie in letzter Zeit im Ausland?"),
    "b6.r": ("لا، لم أغادر البلاد منذ سنوات.", "Нет, я уже много лет не выезжал из страны.", "Nein, ich war seit Jahren nicht mehr im Ausland."),
    "b6.w": ("قيمته ضعيفة هنا: لا توجد حمى ولا علامات عدوى، والأفضل صرف الوقت على عوامل الخطر وعلى الألم نفسه.", "Здесь малоинформативно: нет температуры и признаков инфекции, время лучше потратить на факторы риска и саму боль.", "Hier wenig ergiebig: Es gibt kein Fieber und keine Infektzeichen; die Zeit ist besser für Risikofaktoren und den Schmerz selbst genutzt."),
    "b7": ("هل تشجّع فريق كرة قدم؟", "Вы болеете за какую-нибудь футбольную команду?", "Sind Sie Fan einer Fußballmannschaft?"),
    "b7.r": ("آه... وما علاقة هذا بصدري؟", "Э-э... а какое это имеет отношение к моей груди?", "Äh... was hat das mit meiner Brust zu tun?"),
    "b7.w": ("لا علاقة له بالمشكلة. يجب أن يساعدك كل سؤال على تحديد ما الخطب أو مدى خطورته.", "К проблеме не относится. Каждый вопрос должен помогать понять, что случилось или насколько это опасно.", "Für das Problem ohne Bedeutung. Jede Frage sollte helfen zu entscheiden, was nicht stimmt oder wie gefährlich es ist."),
    "c1": ("لألخّص ما أخبرتني به حتى الآن: هل فهمت ذلك بشكل صحيح؟", "Подведу итог тому, что вы рассказали: правильно ли я всё понял?", "Fasse ich zusammen, was Sie mir bisher erzählt haben: Habe ich das richtig verstanden?"),
    "c1.r": ("نعم، هذا صحيح.", "Да, всё верно.", "Ja, das stimmt."),
    "c2": ("على الأرجح هو شدّ عضلي فلا داعي للقلق.", "Скорее всего, это просто растяжение мышцы, так что волноваться не о чем.", "Das ist wahrscheinlich nur eine Muskelzerrung, also kein Grund zur Sorge."),
    "c2.r": ("آه، ارتحت. لكن والدي... هل أنت متأكد؟", "А, какое облегчение. Но мой отец... вы уверены?", "Oh, das beruhigt mich. Aber mein Vater... sind Sie sicher?"),
    "c2.w": ("طمأنة زائفة قبل تقييم الخطر. قد يكون ضيق الصدر عند الجهد مرضاً في القلب، وقد تؤخر الطمأنة العلاج.", "Ложное успокоение до оценки риска. Сдавление в груди при нагрузке может быть болезнью сердца, и успокоение способно задержать лечение.", "Falsche Beruhigung, bevor das Risiko eingeschätzt wurde. Brustenge bei Belastung kann eine Herzerkrankung sein, und Beruhigung kann die Behandlung verzögern."),
    "c:diagnosis": ("تشخيصك العملي", "Ваш рабочий диагноз", "Ihre Arbeitsdiagnose"),
    "diagnosis.d1": ("التشخيص العملي: متلازمة تاجية حادة (ذبحة صدرية غير مستقرة)", "Рабочий диагноз: острый коронарный синдром (нестабильная стенокардия)", "Arbeitsdiagnose: akutes Koronarsyndrom (instabile Angina pectoris)"),
    "diagnosis.d2": ("التشخيص العملي: ذبحة صدرية مستقرة", "Рабочий диагноз: стабильная стенокардия", "Arbeitsdiagnose: stabile Angina pectoris"),
    "diagnosis.d2.w": ("حدث الألم أثناء الراحة واستمر عشرين دقيقة: هذا متلازمة تاجية حادة إلى أن يثبت العكس، وليس ذبحة مستقرة.", "Боль возникла в покое и длилась двадцать минут: это острый коронарный синдром, пока не доказано обратное, а не стабильная стенокардия.", "Der Schmerz trat in Ruhe auf und dauerte zwanzig Minuten: Das ist bis zum Beweis des Gegenteils ein akutes Koronarsyndrom, keine stabile Angina."),
    "diagnosis.d3": ("التشخيص العملي: ألم عضلي هيكلي في الصدر", "Рабочий диагноз: скелетно-мышечная боль в груди", "Arbeitsdiagnose: muskuloskelettaler Brustschmerz"),
    "diagnosis.d3.w": ("الألم الذي يأتي مع الجهد في وسط الصدر وينتشر إلى الذراع والفك مع تعرّق هو ألم قلبي إلى أن يثبت العكس.", "Боль в центре груди при нагрузке с отдачей в руку и челюсть и потливостью считается сердечной, пока не доказано обратное.", "Zentraler Brustschmerz bei Belastung mit Ausstrahlung in Arm und Kiefer und Schwitzen gilt bis zum Beweis des Gegenteils als kardial."),
    "diagnosis.d4": ("التشخيص العملي: الارتجاع المعدي المريئي", "Рабочий диагноз: гастроэзофагеальная рефлюксная болезнь", "Arbeitsdiagnose: gastroösophageale Refluxkrankheit"),
    "diagnosis.d4.w": ("الارتجاع من التشخيصات التفريقية، لكنه لا يصلح تشخيصاً عملياً ما دام سبب قلبي محتملاً.", "Рефлюкс входит в дифференциальный диагноз, но не может быть рабочим диагнозом, пока вероятна сердечная причина.", "Reflux gehört zur Differenzialdiagnose, darf aber nicht die Arbeitsdiagnose sein, solange eine kardiale Ursache wahrscheinlich ist."),
    "diagnosis.d5": ("التشخيص العملي: انصمام رئوي", "Рабочий диагноз: тромбоэмболия лёгочной артерии", "Arbeitsdiagnose: Lungenembolie"),
    "diagnosis.d5.w": ("لا يوجد ألم عند التنفس ولا سعال ولا تورّم في الساقين: هذا من التشخيصات التفريقية وليس التشخيص الأول.", "Нет боли при дыхании, кашля и отёков ног: это пункт дифференциального диагноза, но не ведущий диагноз.", "Es gibt keinen atemabhängigen Schmerz, keinen Husten und keine Beinschwellung: Das gehört in die Differenzialdiagnose, ist aber nicht die führende Diagnose."),
    "c:differential": ("تشخيصك التفريقي", "Ваш дифференциальный диагноз", "Ihre Differenzialdiagnose"),
    "differential.e1": ("تسلّخ الأبهر", "Расслоение аорты", "Aortendissektion"),
    "differential.e2": ("انصمام رئوي", "Тромбоэмболия лёгочной артерии", "Lungenembolie"),
    "differential.e3": ("الارتجاع المعدي المريئي", "Гастроэзофагеальный рефлюкс", "Gastroösophagealer Reflux (GÖRD)"),
    "differential.e4": ("ألم عضلي هيكلي", "Скелетно-мышечная боль", "Muskuloskelettaler Schmerz"),
    "differential.e5": ("التهاب التامور", "Перикардит", "Perikarditis"),
    "differential.e6": ("التهاب الزائدة الدودية الحاد", "Острый аппендицит", "Akute Appendizitis"),
    "differential.e6.w": ("ليس سبباً لألم الصدر المركزي عند الجهد.", "Не является причиной центральной боли в груди при нагрузке.", "Keine Ursache für zentralen Brustschmerz bei Belastung."),
    "differential.e7": ("الشقيقة", "Мигрень", "Migräne"),
    "differential.e7.w": ("ليست سبباً لألم الصدر هذا.", "Не является причиной этой боли в груди.", "Keine Ursache für diesen Brustschmerz."),
    "c:plan": ("خطتك العاجلة", "Ваш неотложный план", "Ihr unmittelbares Vorgehen"),
    "plan.m1": ("تخطيط قلب كهربائي بـ12 اشتقاقاً وتروبونين بشكل عاجل", "Срочная ЭКГ в 12 отведениях и тропонин", "Dringend ein 12-Kanal-EKG und Troponin"),
    "plan.m2": ("تصعيد الأمر إلى الطبيب الأقدم وطبيب القلب", "Эскалация старшему врачу и кардиологу", "Eskalation an den Oberarzt und die Kardiologie"),
    "plan.m3": ("إعطاء الأسبرين 300 ملغ ما لم يكن هناك مانع", "Дать аспирин 300 мг, если нет противопоказаний", "Aspirin 300 mg geben, sofern keine Kontraindikation besteht"),
    "plan.m4": ("إخراجه من المستشفى مع نصائح ومتابعة عند الطبيب العام", "Выписать с рекомендациями и наблюдением у терапевта", "Mit Ratschlägen entlassen und Kontrolle beim Hausarzt"),
    "plan.m4.w": ("ألم الراحة الذي استمر عشرين دقيقة يحتاج إلى تقييم عاجل وليس إلى الخروج من المستشفى.", "Боль в покое длительностью двадцать минут требует срочной оценки, а не выписки.", "Ein Ruheschmerz von zwanzig Minuten braucht eine dringende Abklärung, keine Entlassung."),
    "plan.m5": ("ترتيب اختبار جهد في العيادة الخارجية", "Назначить амбулаторную нагрузочную пробу", "Einen ambulanten Belastungstest vereinbaren"),
    "plan.m5.w": ("اختبار الجهد غير آمن وبطيء جداً عند الاشتباه بمتلازمة تاجية حادة.", "Нагрузочная проба небезопасна и слишком медленна при подозрении на острый коронарный синдром.", "Ein Belastungstest ist bei Verdacht auf ein akutes Koronarsyndrom unsicher und zu langsam."),
    "plan.m6": ("ترتيب أشعة سينية روتينية للصدر بعد ستة أسابيع", "Назначить плановую рентгенографию грудной клетки через шесть недель", "Eine routinemäßige Röntgenaufnahme des Thorax in sechs Wochen vereinbaren"),
    "plan.m6.w": ("ليس استجابة مناسبة لمتلازمة تاجية حادة محتملة.", "Это неподходящий ответ на возможный острый коронарный синдром.", "Keine angemessene Reaktion auf ein mögliches akutes Koronarsyndrom."),
}


def _merge() -> None:
    from app.seed import osce_menu_tr_b, osce_menu_tr_c

    for part in (osce_menu_tr_b.TR, osce_menu_tr_c.TR):
        TR.update(part)


_merge()


def pairs(lang_index: int) -> dict[str, str]:
    """{English text: translation} for one language (0 = Arabic, 1 = Russian, 2 = German), built from the menus and the authored patient lines."""
    from app.seed.osce import STATIONS
    from app.seed.osce_menus import MENUS

    out: dict[str, str] = {}
    missing: list[str] = []

    def put(station: str, key: str, english: str, group: str = "") -> None:
        got = TR.get(station, {}).get(key)
        if got is None:
            missing.append(f"{station[:24]}: {key}")
        else:
            out[english] = got[lang_index]

    for st in STATIONS:
        title = st["title"]
        menu = MENUS[title]
        for g in menu["groups"]:
            put(title, "g:" + g["title"], g["title"])
            for o in g["options"]:
                put(title, o["id"], o["text"])
                if o.get("reply"):
                    put(title, o["id"] + ".r", o["reply"])
                if o.get("why"):
                    put(title, o["id"] + ".w", o["why"])
        for c in menu.get("conclusion", []):
            put(title, "c:" + c["id"], c["label"])
            for o in c["options"]:
                put(title, f"{c['id']}.{o['id']}", o["text"])
                if o.get("why"):
                    put(title, f"{c['id']}.{o['id']}.w", o["why"])
        if st["patient_state"].get("mode") != "examiner":
            for f in st["patient_state"]["facts"]:
                put(title + "#facts", "fact." + f["id"], f["reveal"])
    if missing:
        raise SystemExit("no hand-written translation for: " + "; ".join(missing[:12]) + (f" (+{len(missing) - 12} more)" if len(missing) > 12 else ""))
    return out


def write_bundles() -> dict[str, int]:
    """Store the hand-written lines as curated entries (they override machine ones). Every one must pass the same checks as any translation."""
    from app.services import translate

    done: dict[str, int] = {}
    for idx, lang in enumerate(("ar", "ru", "de")):
        entries = translate.read_bundle(lang)
        n = 0
        for en, tr in pairs(idx).items():
            if not translate.valid_translation(en, tr, lang):
                raise SystemExit(f"{lang}: translation fails the checks (numbers, script): {en[:60]!r} -> {tr[:60]!r}")
            entries[translate.text_hash(en)] = {"en": en, "t": tr, "by": "curated"}
            n += 1
        translate.write_bundle(lang, entries)
        done[lang] = n
    return done


if __name__ == "__main__":
    print(write_bundles())
