import re

# Known agro & general product anchors -> canonical base names
_CROP_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"\b(?:пшениц[а-яё]*|пшеничн[а-яё]*|пшеничк[а-яё]*)"
            r"(?:\s+(?:продовольственн[а-яё]+|фуражн[а-яё]+))?"
            r"(?:\s*([1-5])\s*(?:-\s*(?:го|й)\s*)?(?:кл(?:асс[а-яё]*)?))?",
            re.IGNORECASE,
        ),
        "Пшеница",
    ),
    (re.compile(r"\bячмен[а-яё]*(?:\s+фуражн[а-яё]+)?", re.IGNORECASE), "Ячмень"),
    (re.compile(r"\bкукуруз[а-яё]*", re.IGNORECASE), "Кукуруза"),
    (re.compile(r"\b(?:подсолнечник[а-яё]*|семечк[а-яё]+)", re.IGNORECASE), "Подсолнечник"),
    (re.compile(r"\bсо[яиюе]\b", re.IGNORECASE), "Соя"),
    (re.compile(r"\bрапс[а-яё]*", re.IGNORECASE), "Рапс"),
    (re.compile(r"\b(?:ов[её]с|овса|овсу|овсом)\b", re.IGNORECASE), "Овёс"),
    (re.compile(r"\b(?:рожь|ржи|рожью)\b", re.IGNORECASE), "Рожь"),
    (re.compile(r"\bгорох[а-яё]*", re.IGNORECASE), "Горох"),
    (re.compile(r"\bнут[ауом]?\b", re.IGNORECASE), "Нут"),
    (re.compile(r"\bгречих[а-яё]*", re.IGNORECASE), "Гречиха"),
    (re.compile(r"\b(?:л[её]н|льна|льну)\b", re.IGNORECASE), "Лён"),
]

_DO_NOT_CALL_PATTERNS = [
    re.compile(r"не\s+звонит[еь]", re.IGNORECASE),
    re.compile(r"не\s+перезванивайт[еь]", re.IGNORECASE),
    re.compile(r"(?:больше\s+)?не\s+набирайт[еь]", re.IGNORECASE),
    re.compile(r"больше\s+(?:сюда\s+|мне\s+)?не\s+звон", re.IGNORECASE),
    re.compile(r"удалит[еь]\s+(?:мой\s+|этот\s+)?номер", re.IGNORECASE),
    re.compile(r"исключит[еь]\s+из\s+(?:базы|обзвона)", re.IGNORECASE),
    re.compile(r"прекратит[еь]\s+звон", re.IGNORECASE),
    re.compile(r"хватит\s+(?:мне\s+|сюда\s+)?звон", re.IGNORECASE),
    re.compile(r"в\s+ч[её]рн[ыо][йм]\s+спис", re.IGNORECASE),
    re.compile(r"в\s+стоп[\s-]?лист", re.IGNORECASE),
]

_NON_TARGET_PATTERNS = [
    re.compile(r"не\s+занимаемся\s+(?:сельхоз|зерн|агро|посев|выращив)", re.IGNORECASE),
    re.compile(r"мы\s+этим\s+не\s+занимаемся", re.IGNORECASE),
    re.compile(r"сами\s+не\s+выращиваем", re.IGNORECASE),
    re.compile(r"не\s+выращиваем", re.IGNORECASE),
    re.compile(r"не\s+(?:сельхоз|агро|фермер)", re.IGNORECASE),
    re.compile(
        r"(?:у\s+нас|мы|это)\s+(?:автосервис|автомойк|магазин|шиномонтаж|стоматолог|офис|склад\s+строй|логистик|такси|квартир)",
        re.IGNORECASE,
    ),
    re.compile(r"ошиблись\s+номером", re.IGNORECASE),
    re.compile(r"не\s+по\s+адресу", re.IGNORECASE),
    re.compile(r"не\s+наш\s+профиль", re.IGNORECASE),
    re.compile(r"зерном\s+не\s+занима", re.IGNORECASE),
    re.compile(r"частн(?:ое|ый)\s+лицо", re.IGNORECASE),
]

_TIME_TAIL = (
    r"(?:\d{1,2}(?::\d{2})?(?:\s*час[а-яё]*)?(?:\s+(?:утра|дня|вечера|ночи))?"
    r"|час(?:\s+дня)?)"
)
_STT_FILLER_RE = re.compile(
    r"(?<![А-ЯЁа-яёA-Za-z])"
    r"(?:э(?:[\s\-–—]*э)+|а(?:[\s\-–—]*а)+|м(?:[\s\-–—]*м)+)"
    r"(?![А-ЯЁа-яёA-Za-z])[,.;]?",
    re.IGNORECASE,
)
_CALLBACK_PHRASE_RE = re.compile(
    rf"\b(?P<day>послезавтра|завтра|сегодня)\b[^.!?;\n]{{0,45}}?"
    rf"\b(?:в|к|около|после)\s*,?\s*(?P<time>{_TIME_TAIL})\b",
    re.IGNORECASE,
)
_DAY_PART_CALLBACK_RE = re.compile(
    r"\b(?P<day>послезавтра|завтра|сегодня)\s+(?P<time>утром|дн[её]м|после\s+обеда|вечером)\b",
    re.IGNORECASE,
)
_SPOKEN_TIME_AFTER_PREP_RE = re.compile(
    rf"\b(?:в|к|около|после)\s*,?\s*(?P<time>{_TIME_TAIL})\b",
    re.IGNORECASE,
)
_EVENING_CALLBACK_PATTERNS = [
    re.compile(r"(?:перезвонит[еь]|наберит[еь]|позвонит[еь]|давайте|свяжемся)\s+(?:мне\s+)?(?:сегодня\s+)?вечером", re.IGNORECASE),
    re.compile(
        rf"(?:перезвонит[еь]|наберит[еь]|позвонит[еь])\b[^.!?;\n]{{0,35}}?\b(?:в|к|после|около)\s*,?\s*{_TIME_TAIL}",
        re.IGNORECASE,
    ),
    re.compile(r"вечером\s+(?:в|около|после)\s*,?\s*\d{1,2}", re.IGNORECASE),
    re.compile(
        r"(?:завтра|сегодня|послезавтра)\s+(?:утром|дн[её]м|после\s+обеда|вечером|"
        r"в\s*,?\s*\d{1,2}(?::\d{2})?(?:\s*час[а-яё]*)?(?:\s+(?:утра|дня|вечера|ночи))?|"
        r"в\s+час(?:\s+дня)?)",
        re.IGNORECASE,
    ),
    _CALLBACK_PHRASE_RE,
    _DAY_PART_CALLBACK_RE,
    re.compile(r"(?<!не\s)(?:сейчас\s+)?(?<!не\s)(?:заня[тта]|на\s+совещании|на\s+комбайне|неудобно\s+говорить)", re.IGNORECASE),
]

_SUPPLIER_WILL_CALL_BACK_RE = re.compile(
    r"\b(?:я\s+(?:сам[а]?\s+)?(?:вам\s+|тебе\s+)?(?:позже\s+)?(?:перезвоню|наберу|позвоню)|"
    r"сам[а]?\s+(?:вам\s+)?(?:позже\s+)?(?:перезвоню|наберу|позвоню))\b",
    re.IGNORECASE,
)
_OUTBOUND_CALLBACK_REQUEST_RE = re.compile(
    r"\b(?:перезвонит[еь]|наберит[еь]|позвонит[еь])(?:\s+мне)?\b",
    re.IGNORECASE,
)
_UNSAFE_DRIVING_RE = re.compile(r"\bза\s+рул[её]м\b", re.IGNORECASE)
_MESSENGER_REQUEST_RE = re.compile(
    r"(?:скиньт[еь]|пришлит[еь]|отправьт[еь]|напишит[еь])\b.*?(?:вотсап|вацап|whatsapp|телеграм|telegram|\bтг\b|почт[уеы]|email|мейл|смс)",
    re.IGNORECASE,
)
_LOGISTICS_DATE_ONLY_RE = re.compile(
    r"\b(?:загрузк[аиу]|отгрузк[аиу]|вывоз|поставк[аиу]|доставк[аиу])\s+(?:с\s+|после\s+|в\s+)?(?:\d{1,2}\s+[а-яё]+|[а-яё]+)",
    re.IGNORECASE,
)

_FUTURE_DATE_PATTERNS = [
    re.compile(r"пока\s+не\s+прода[юеё]", re.IGNORECASE),
    re.compile(r"после\s+уборки", re.IGNORECASE),
    re.compile(r"будем\s+продавать\s+позже", re.IGNORECASE),
    re.compile(r"(?:урожай|зерно)\s+(?:ещ[её]\s+)?в\s+поле", re.IGNORECASE),
    re.compile(r"(?:в|к)\s+(?:июл[ею]|август[еу]|сентябр[ею]|октябр[ею]|ноябр[ею])", re.IGNORECASE),
    re.compile(
        r"\b\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)\b",
        re.IGNORECASE,
    ),
    re.compile(r"через\s+(?:месяц|недел[юи]|пару\s+недель|полтора\s+месяца|\d+\s*(?:недел|месяц))", re.IGNORECASE),
]

_NO_STOCK_PATTERNS = [
    re.compile(r"вс[её]\s+(?:уже\s+)?(?:продал[аи]?|реализовал[аи]?|отгрузил[аи]?)", re.IGNORECASE),
    re.compile(r"уже\s+вс[её]\s+(?:продал[аи]?|реализовал[аи]?|отгрузил[аи]?)", re.IGNORECASE),
    re.compile(
        r"(?:товара|объ[её]мов|зерна|продукции|зерновых|урожая)(?:\s+(?:сейчас|вообще|уже))?\s+нет[а-яё]*\b",
        re.IGNORECASE,
    ),
    re.compile(r"склады\s+пуст", re.IGNORECASE),
    re.compile(r"\bничего\s+(?:не\s+осталось|нет[а-яё]*\b)", re.IGNORECASE),
    re.compile(r"\bнет,\s*ничего\s+нет\b", re.IGNORECASE),
    re.compile(
        r"\b(?:ничего|нихрена|нихуя|нифига|ни\s+черта)\s+(?:(?:сейчас|вообще|уже)\s+)*нет[а-яё]*\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:вообще\s+)?пусто\b|\b(?:вообще\s+)?пуст(?:ой|ая|ые)\b", re.IGNORECASE),
    re.compile(
        r"\bвс[её]\s+(?:уже\s+)?(?:ушл[оа]|разошл[оа-яё]*|продано|реализовано|отгружено|кончил[оась]*)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\bголяк\b", re.IGNORECASE),
]

_CROP_NEGATION_RE = re.compile(
    r"(?:\bнет[у]?\b|\bпока\s+нет\b|\bне\s+прода[юеём]\b|\bне\s+выращива\w*\b|\bне\s+занима\w*\b|"
    r"\bуже\s+(?:вс[её]\s+)?продал\w*\b|\bне\s+осталось\b|\bотсутству\w*\b|\bпока\s+не\s+прода\w*\b)",
    re.IGNORECASE,
)

_ORG_RE = re.compile(
    r"\b((?:ООО|ОАО|ЗАО|ПАО|АО|КФХ|СПК|ИП|Агрофирма|Колхоз)\s*[«\"„]?[А-ЯЁA-Z][А-ЯЁа-яёA-Za-z0-9\- ]{1,35}[»\"”]?)"
)
_CONTACT_NAME_RE = re.compile(
    r"(?:меня\s+зовут|контактное\s+лицо|зовите\s+меня|можно\s+обращаться(?:\s+ко\s+мне)?)\s+([А-ЯЁ][а-яё]{2,20}(?:\s+[А-ЯЁ][а-яё]{2,20})?)"
)
_TIME_HHMM_RE = re.compile(r"\b([01]?\d|2[0-3]):([0-5]\d)\b")
_SPECIFIC_DATE_RE = re.compile(
    r"(\b\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|октября|ноября|декабря)(?:\s+\d{4})?\b"
    r"|\b\d{1,2}\.\d{2}(?:\.\d{2,4})?\b)",
    re.IGNORECASE,
)
_VAGUE_FUTURE_DATE_RE = re.compile(
    r"("
    r"через\s+(?:месяц|недел[юи]|пару\s+недель|полтора\s+месяца|\d+\s*(?:недел[иь]|месяц[ае]?в?))"
    r"|(?:послезавтра|завтра|сегодня)\b[^.!?;\n]{0,45}?"
    r"\b(?:в|к|около|после)\s*,?\s*(?:\d{1,2}(?::\d{2})?(?:\s*час[а-яё]*)?(?:\s+(?:утра|дня|вечера|ночи))?|час(?:\s+дня)?)"
    r"|(?:послезавтра|завтра|сегодня)\s+(?:утром|дн[её]м|после\s+обеда|вечером)\b"
    r"|после\s+обеда"
    r"|в\s+(?:июле|августе|сентябре|октябре|ноябре)"
    r"|после\s+уборки"
    r")",
    re.IGNORECASE,
)
