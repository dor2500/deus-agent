# DEUS לאנדרואיד

אפליקציה ל-DEUS בטלפון. היא עונה דרך [DEUS שבמחשב](../README.md), עם החשבונות שכבר מחוברים בו, ובלי מפתח API.
פקודות פשוטות (שעה, טיימר, תזכורת, חיוג, ניווט, פנס, עוצמה, פתיחת אפליקציה) עובדות גם בלי המחשב.

- צד המחשב: `src/phone.py`.
- בנייה: `./gradlew testDebugUnitTest assembleRelease`, עם `DEUS_KEYSTORE_PATH` ו-`DEUS_KEYSTORE_PASSWORD` בסביבה.
- `ui/js/{audio,eye,liquid,terms}.js`, ‏`ui/css/{base,eye}.css` והתמונה מועתקים מ-`ui/` ומ-`assets/` בלי שינוי.
