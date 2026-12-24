package io.github.dor2500.deus

import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.time.LocalDateTime

class LogicTest {
    private val now = LocalDateTime.of(2026, 12, 24, 17, 5)
    private fun find(text: String) = Shortcuts.find(text, now) { AppNames.match(it, listOf("Chrome", "WhatsApp", "שעון")) != null }
    private fun run(text: String) = find(text) as Command.Run

    @Test
    fun `time and date`() {
        assertEquals(Command.Say("השעה חמש וחמש דקות."), find("מה השעה?"))
        assertEquals(Command.Say("השעה חמש וחמש דקות."), find("דאוס, מה השעה"))
        assertEquals(Command.Say("היום יום חמישי, 24 בדצמבר."), find("איזה יום היום"))
    }

    @Test
    fun `timers and reminders`() {
        assertEquals(600, run("שים טיימר לעשר דקות").arguments["in_seconds"])
        assertEquals(5400, run("תפעיל טיימר של שעה וחצי").arguments["in_seconds"])
        assertEquals(1200, run("שים טיימר ל-20 דקות").arguments["in_seconds"])
        val reminder = run("תזכיר לי בעוד חצי שעה להוציא את הכביסה")
        assertEquals("להוציא את הכביסה", reminder.arguments["text"])
        assertEquals(1800, reminder.arguments["in_seconds"])
        assertNull(find("תזכיר לי בעוד שעה לאכול ואז תשים מוזיקה"))
    }

    @Test
    fun `phone commands`() {
        assertEquals("אמא", run("תתקשר לאמא").arguments["who"])
        assertEquals("תל אביב", run("נווט לתל אביב").arguments["place"])
        assertEquals("flashlight", run("תדליק את הפנס").tool)
        assertEquals(50, run("תעביר את הווליום ל-50 אחוז").arguments["percent"])
        assertEquals(mapOf("hour" to 7, "minute" to 30, "label" to "דאוס"), run("תעיר אותי ב-7:30").arguments)
        assertEquals("open_phone_app", run("תפתח את וואטסאפ").tool)
    }

    @Test
    fun `everything else goes to the AI`() {
        assertNull(find("תפתח את כרום במחשב"))
        assertNull(find("תפתח את האפליקציה שלא קיימת"))
        assertNull(find("מי היה ראש הממשלה הראשון"))
        assertNull(find("תעיר אותי ב-27:30"))
    }

    @Test
    fun `app names`() {
        val installed = listOf("Chrome", "Clock", "WhatsApp", "בנק")
        assertEquals("Chrome", AppNames.match("כרום", installed))
        assertEquals("Clock", AppNames.match("השעון", installed))
        assertEquals("בנק", AppNames.match("הבנק", installed))
        assertEquals("WhatsApp", AppNames.match("whatsapp", installed))
        assertNull(AppNames.match("משהו", installed))
    }

    @Test
    fun `sentences like on the computer`() {
        assertEquals(listOf("כן. אני רואה את הכול מכאן.", "סוף הדרך קרוב."), Sentences.split("**כן.** אני רואה את הכול מכאן. סוף הדרך קרוב."))
        assertEquals(emptyList<String>(), Sentences.split("... !"))
        assertEquals(2, Sentences.split("זאת התחלה ארוכה של משפט אחד, ואחריה ההמשך שלו.").size)
    }

    @Test
    fun `repeating reminders`() {
        val at = LocalDateTime.of(2026, 12, 24, 8, 0) // Thursday
        assertEquals(at.plusDays(1), Reminders.next(at, "daily", now))
        assertEquals(at.plusDays(3), Reminders.next(at, "workdays", now))
        assertEquals(at.plusDays(7), Reminders.next(at, "weekly", now))
        assertNull(Reminders.next(at, "", now))
    }

    @Test
    fun `pairing codes`() {
        val print = "a1".repeat(32)
        assertEquals(PairingCode(listOf("192.168.1.5", "100.64.1.2"), 47815, print, "s"), PairingCode.read(" deus1|192.168.1.5,100.64.1.2|47815|$print|s\n"))
        for (bad in listOf("", "https://x.example", "deus1|evil.example|47815|$print|s", "deus1|1.2.3.4|0|$print|s", "deus1|1.2.3.4|1|zz|s", "deus1|1.2.3.4|1|$print|")) {
            assertNull(PairingCode.read(bad))
        }
    }

    @Test
    fun `numbers for WhatsApp`() {
        assertEquals("972501234567", Tools.international("050-123-4567"))
        assertEquals("972501234567", Tools.international("+972 50-123-4567"))
        assertEquals("14155550100", Tools.international("0014155550100"))
    }
}
