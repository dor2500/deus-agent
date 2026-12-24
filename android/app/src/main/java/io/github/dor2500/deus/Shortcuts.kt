package io.github.dor2500.deus

import java.time.LocalDateTime

/** Hebrew numbers from 0 to 100, as they are spoken with hours, minutes and percents. */
object Numbers {
    private val ONES = listOf(
        "אפס", "אחת", "שתיים", "שלוש", "ארבע", "חמש", "שש", "שבע", "שמונה", "תשע", "עשר", "אחת עשרה", "שתים עשרה",
        "שלוש עשרה", "ארבע עשרה", "חמש עשרה", "שש עשרה", "שבע עשרה", "שמונה עשרה", "תשע עשרה",
    )
    private val TENS = listOf("", "", "עשרים", "שלושים", "ארבעים", "חמישים", "שישים", "שבעים", "שמונים", "תשעים", "מאה")

    fun say(number: Int): String = when {
        number < 20 -> ONES[number]
        number % 10 == 0 -> TENS[number / 10]
        else -> "${TENS[number / 10]} ו${ONES[number % 10]}"
    }

    // Speech recognition also writes some of them in other ways.
    private val WORDS = (0..100).associateBy(::say) +
        mapOf("שתי" to 2, "שתים" to 2, "שניים" to 2, "חמישה" to 5, "עשרה" to 10, "שתיים עשרה" to 12)

    private val FIXED = mapOf(
        "דקה" to 60, "דקה וחצי" to 90, "דקותיים" to 120, "חצי דקה" to 30, "רבע שעה" to 900, "חצי שעה" to 1800,
        "שעה" to 3600, "שעה ורבע" to 4500, "שעה וחצי" to 5400, "שעתיים" to 7200, "שעתיים וחצי" to 9000,
    )
    private val UNITS = mapOf("שניות" to 1, "דקות" to 60, "שעות" to 3600)

    fun read(text: String): Int? =
        if (text.length in 1..4 && text.all { it in '0'..'9' }) text.toInt() else WORDS[text]

    /** A length of time in seconds, such as "עשר דקות", "חצי שעה" or "שעה וחצי". */
    fun readSeconds(text: String): Int? {
        FIXED[text]?.let { return it }
        val unit = UNITS[text.substringAfterLast(' ')] ?: return null
        val seconds = unit * (read(text.substringBeforeLast(' ')) ?: return null)
        return seconds.takeIf { it in 1..24 * 3600 }
    }
}

/** What a simple request asks for. */
sealed interface Command {
    data class Say(val text: String) : Command

    /** Run a tool, and say [said] unless it has better words or fails. */
    data class Run(val tool: String, val arguments: Map<String, Any>, val said: String) : Command
}

/**
 * Simple requests that need no AI, so they also work without the computer.
 *
 * Only a whole request that matches exactly is handled here. Anything else, including a request with two parts,
 * goes to the AI.
 */
object Shortcuts {
    private const val PLEASE = "(?:בבקשה )?"
    private const val LENGTH = "((?:\\S+ ){0,3}?(?:שניות|דקות|שעות|דקה וחצי|חצי דקה|דקה|רבע שעה|חצי שעה|שעה ורבע|שעה וחצי|שעה|שעתיים וחצי|שעתיים))"
    private val OPEN = Regex("^$PLEASE(?:ת?פתחי?|ת?פעילי?|הפעל|הפעילי?|תריץ|הרץ)(?: לי)?(?: את)? (.+?)(?: בבקשה)?$")
    private val CALL = Regex("^$PLEASE(?:ת?תקשרי?|התקשרי?|ת?חייגי?|חייג) ל-? ?(.+?)(?: בבקשה)?$")
    private val GO = Regex("^$PLEASE(?:ת?נווטי?|נווט|קח אותי|תיקח אותי|ניווט) ל-? ?(.+?)(?: בבקשה)?$")
    private val WAKE = Regex("^$PLEASE(?:ת?עירי?|העירי?|תעיר) אותי ב-? ?(\\d{1,2}):(\\d{2})$")
    private val VOLUME = Regex("^(?:ת?שי(?:ם|מי)|תעביר|תגביר|תנמיך|תוריד|תעלה|הגבר|הנמך)(?: לי)? את (?:ה?ווליום|עוצמת הקול|ה?עוצמה) (?:ל-? ?|על )(.+?)(?: אחוז(?:ים)?)?$")
    private val REMIND = Regex("^${PLEASE}תזכירי? לי (?:ב?עוד) $LENGTH (ל\\S.*|ש\\S.*)$")
    private val TIMER = Regex("^$PLEASE(?:ת?שי(?:ם|מי)|תפעילי?|תכוון|תעשה)(?: לי)? טיימר (?:ל-? ?|של |על )$LENGTH$")
    private val SECOND_REQUEST = Regex(" (?:ו?אחר כך|ואז|ות[א-ת]{2,}) ?")
    private val ELSEWHERE = Regex("(?:^| )(?:במחשב|בבית|בטלוויזיה)(?: |$)")

    private val TIME = setOf("מה השעה", "מה השעה עכשיו", "איזה שעה", "איזו שעה עכשיו", "איזה שעה עכשיו", "תגיד לי מה השעה")
    private val DATE = setOf("איזה יום היום", "מה התאריך", "מה התאריך היום", "איזה תאריך היום", "מה היום")
    private val DAYS = listOf("שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון")
    private val MONTHS = listOf("ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט", "ספטמבר", "אוקטובר", "נובמבר", "דצמבר")

    private val FIXED: Map<String, Command> = buildMap {
        fun add(command: Command, vararg phrases: String) = phrases.forEach { put(it, command) }
        fun media(command: String, said: String) = Command.Run("phone_media", mapOf("command" to command), said)
        add(media("up", "הגברתי."), "תגביר", "הגבר", "תגביר את הווליום", "תגביר את עוצמת הקול")
        add(media("down", "הנמכתי."), "תנמיך", "הנמך", "תנמיך את הווליום", "תנמיך את עוצמת הקול")
        add(media("next", "עברתי הלאה."), "השיר הבא", "תעביר שיר", "תעבור לשיר הבא")
        add(media("previous", "חזרתי אחורה."), "השיר הקודם", "תחזור לשיר הקודם")
        add(media("pause", "עצרתי."), "תעצור את המוזיקה", "עצור את המוזיקה", "תפסיק את המוזיקה")
        val light = { on: Boolean, said: String -> Command.Run("flashlight", mapOf("on" to on), said) }
        add(light(true, "הדלקתי."), "תדליק פנס", "תדליק את הפנס", "הדלק פנס", "הדלק את הפנס", "פנס")
        add(light(false, "כיביתי."), "תכבה פנס", "תכבה את הפנס", "כבה פנס", "כבה את הפנס")
        add(Command.Run("phone_battery", emptyMap(), ""), "כמה סוללה יש", "כמה סוללה יש לי", "כמה סוללה נשארה", "מה מצב הסוללה")
    }

    fun clean(text: String): String =
        text.replace('׳', '\'').replace('’', '\'').replace(Regex("[^\\p{L}\\p{N}\\s'+#.:-]"), " ")
            .trim().split(Regex("\\s+")).joinToString(" ").trim(' ', '.')

    /** The wake name is not part of the request. */
    private fun withoutName(text: String) = text.replace(Regex("^(?:(?:היי|הי|שלום) )?דאוס (?=\\S)"), "")

    /** [isApp] says whether an app with this spoken name is installed. */
    fun find(said: String, now: LocalDateTime, isApp: (String) -> Boolean): Command? {
        val text = withoutName(clean(said))
        FIXED[text]?.let { return it }
        if (text in TIME) return Command.Say(time(now))
        if (text in DATE) return Command.Say(date(now))
        if (ELSEWHERE.containsMatchIn(text)) return null

        VOLUME.matchEntire(text)?.let { match ->
            val percent = Numbers.read(match.groupValues[1])?.takeIf { it <= 100 } ?: return null
            return Command.Run("phone_volume", mapOf("percent" to percent), "העוצמה עכשיו ${Numbers.say(percent)} אחוז.")
        }
        if (SECOND_REQUEST.containsMatchIn(text)) return null
        TIMER.matchEntire(text)?.let { match ->
            val seconds = Numbers.readSeconds(match.groupValues[1]) ?: return null
            return Command.Run("set_reminder", reminder("הטיימר הסתיים", seconds), "הפעלתי טיימר: ${match.groupValues[1]}.")
        }
        REMIND.matchEntire(text)?.let { match ->
            val seconds = Numbers.readSeconds(match.groupValues[1]) ?: return null
            return Command.Run("set_reminder", reminder(match.groupValues[2], seconds), "אזכיר לך בעוד ${match.groupValues[1]}.")
        }
        WAKE.matchEntire(text)?.let { match ->
            val (hour, minute) = match.destructured.let { (h, m) -> h.toInt() to m.toInt() }
            if (hour > 23 || minute > 59) return null
            return Command.Run("set_phone_alarm", mapOf("hour" to hour, "minute" to minute, "label" to "דאוס"), "כיוונתי שעון מעורר ל-${match.groupValues[1]}:${match.groupValues[2]}.")
        }
        CALL.matchEntire(text)?.let { return Command.Run("call_from_phone", mapOf("who" to it.groupValues[1]), "החיוג מוכן. נשאר ללחוץ.") }
        GO.matchEntire(text)?.let { return Command.Run("navigate", mapOf("place" to it.groupValues[1]), "פותח ניווט אל ${it.groupValues[1]}.") }
        OPEN.matchEntire(text)?.let {
            val name = it.groupValues[1]
            if (isApp(name)) return Command.Run("open_phone_app", mapOf("name" to name), "פותח את $name.")
        }
        return null
    }

    private fun reminder(text: String, seconds: Int) = mapOf("text" to text, "at" to "", "in_seconds" to seconds, "repeat" to "once")

    private fun time(now: LocalDateTime): String {
        val minutes = when (now.minute) {
            0 -> " בדיוק"
            1 -> " ודקה"
            else -> " ו${Numbers.say(now.minute)} דקות"
        }
        return "השעה ${Numbers.say((now.hour + 11) % 12 + 1)}$minutes."
    }

    private fun date(now: LocalDateTime): String {
        val day = DAYS[now.dayOfWeek.value - 1]
        return "היום ${if (day == "שבת") "" else "יום "}$day, ${now.dayOfMonth} ב${MONTHS[now.monthValue - 1]}."
    }
}

/** Finds an installed app by the name the user said. */
object AppNames {
    // Spoken Hebrew names to what the app may be called on the phone.
    private val OTHER = mapOf(
        "כרום" to listOf("Chrome"), "גוגל כרום" to listOf("Chrome"), "וואטסאפ" to listOf("WhatsApp"), "ווטסאפ" to listOf("WhatsApp"),
        "ואטסאפ" to listOf("WhatsApp"), "טלגרם" to listOf("Telegram"), "יוטיוב" to listOf("YouTube"), "ספוטיפיי" to listOf("Spotify"),
        "ג'ימייל" to listOf("Gmail"), "גימייל" to listOf("Gmail"), "מייל" to listOf("Gmail"), "מפות" to listOf("Maps", "מפות Google"),
        "וויז" to listOf("Waze"), "ווייז" to listOf("Waze"), "פייסבוק" to listOf("Facebook"), "אינסטגרם" to listOf("Instagram"),
        "טיקטוק" to listOf("TikTok"), "נטפליקס" to listOf("Netflix"), "דיסקורד" to listOf("Discord"), "ביט" to listOf("bit"),
        "קלוד" to listOf("Claude"), "ג'מיני" to listOf("Gemini"), "גמיני" to listOf("Gemini"),
        "מצלמה" to listOf("Camera"), "הגדרות" to listOf("Settings"), "שעון" to listOf("Clock"), "מחשבון" to listOf("Calculator"),
        "יומן" to listOf("Calendar"), "לוח שנה" to listOf("Calendar"), "תמונות" to listOf("Photos", "Google Photos"),
        "גלריה" to listOf("Gallery", "Photos"), "טלפון" to listOf("Phone"), "אנשי קשר" to listOf("Contacts"), "הודעות" to listOf("Messages"),
        "קבצים" to listOf("Files"), "חנות" to listOf("Play Store"), "חנות פליי" to listOf("Play Store", "Google Play Store"),
    )

    fun match(spoken: String, installed: Collection<String>): String? {
        val byName = installed.associateBy { it.lowercase() }
        val names = listOf(spoken, spoken.removePrefix("אפליקציית ").removePrefix("האפליקציה "), spoken.removePrefix("ה"))
        return names.distinct().firstNotNullOfOrNull { name ->
            (listOf(name) + OTHER[name].orEmpty()).firstNotNullOfOrNull { byName[it.lowercase()] }
        }
    }
}

/** Splits an answer so that the first part can play while the others are prepared. */
object Sentences {
    private const val MINIMUM = 24
    private val MARKUP = Regex("[*_`#>|~]+")
    private val URL = Regex("https?://\\S+")
    private val COMMA = Regex("^([^.!?…\\n]{$MINIMUM,}?,)\\s+")
    private val END = Regex("(?<=[.!?…])\\s+|\\n+")
    private val WORD = Regex("[\\p{L}\\p{N}]")

    fun split(text: String): List<String> {
        val clean = COMMA.replace(text.replace(URL, "").replace(MARKUP, "").trimStart()) { it.groupValues[1] + "\n" }
        val chunks = mutableListOf<String>()
        for (piece in clean.split(END).map(String::trim)) {
            if (!WORD.containsMatchIn(piece)) continue
            if (chunks.isNotEmpty() && chunks.last().length < MINIMUM) chunks[chunks.lastIndex] += " $piece" else chunks += piece
        }
        return chunks
    }
}
