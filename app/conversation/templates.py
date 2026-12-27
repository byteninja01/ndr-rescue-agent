"""Multilingual reply templates (LANG-5, LANG-6, SAFE-5).

All customer-facing strings live in this single file for fluent-reader review.
"""

from typing import Any

# Every template key MUST exist in all four languages: en, hi, hinglish, ta.
TEMPLATES: dict[str, dict[str, str]] = {
    "open_customer_not_reachable": {
        "en": (
            "Hi {customer_name}, this is Dellivery regarding your {brand} order ({item_name}, "
            "AWB ending {awb_last4}). Delivery was missed as you were unreachable. "
            "Do you still want it? Please share a day (today to 3 days ahead, except Sunday) "
            "and slot (morning/afternoon/evening). Reply STOP to opt out."
        ),
        "hi": (
            "नमस्ते {customer_name}, {brand} के आपके ऑर्डर ({item_name}, AWB अंत {awb_last4}) के लिए "
            "Dellivery से संदेश है। संपर्क न हो पाने के कारण डिलीवरी नहीं हो सकी। "
            "क्या आप अभी भी ऑर्डर चाहते हैं? कृपया दिन (आज से 3 दिन के भीतर, रविवार छोड़कर) "
            "और समय (सुबह/दोपहर/शाम) बताएं। संदेश रोकने के लिए STOP लिखें।"
        ),
        "hinglish": (
            "Hi {customer_name}, Dellivery se aapke {brand} order ({item_name}, AWB ending {awb_last4}) "
            "ke baare mein message hai. Aapse contact nahi ho paya isliye delivery miss hui. "
            "Kya aapko order abhi bhi chahiye? Day (aaj se 3 din tak, Sunday chhodkar) aur "
            "slot (morning/afternoon/evening) batayein. Band karne ke liye STOP likhein."
        ),
        "ta": (
            "வணக்கம் {customer_name}, உங்கள் {brand} ஆர்டர் ({item_name}, AWB முடிவு {awb_last4}) "
            "தொடர்பாக Dellivery-இலிருந்து. உங்களைத் தொடர்பு கொள்ள முடியாததால் டெலிவரி தவறியது. "
            "ஆர்டர் இன்னும் வேண்டுமா? நாள் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் "
            "நேரம் (காலை/மதியம்/மாலை) கூறவும். நிறுத்த STOP என அனுப்பவும்."
        ),
    },
    "open_future_delivery_requested": {
        "en": (
            "Hi {customer_name}, this is Dellivery for your {brand} order ({item_name}, "
            "AWB ending {awb_last4}). You requested delivery later. Which day (today to 3 days ahead, "
            "except Sunday) and slot (morning/afternoon/evening) works for you? Reply STOP to opt out."
        ),
        "hi": (
            "नमस्ते {customer_name}, {brand} के आपके ऑर्डर ({item_name}, AWB अंत {awb_last4}) के लिए "
            "Dellivery से संदेश है। आपने बाद में डिलीवरी का अनुरोध किया था। कृपया दिन (आज से 3 दिन के भीतर, "
            "रविवार छोड़कर) और समय (सुबह/दोपहर/शाम) बताएं। रोकने के लिए STOP लिखें।"
        ),
        "hinglish": (
            "Hi {customer_name}, Dellivery se aapke {brand} order ({item_name}, AWB ending {awb_last4}) "
            "ke liye. Aapne baad mein delivery maangi thi. Kaunse din (aaj se 3 din tak, Sunday chhodkar) "
            "aur slot (morning/afternoon/evening) mein bhejein? Band karne ke liye STOP likhein."
        ),
        "ta": (
            "வணக்கம் {customer_name}, உங்கள் {brand} ஆர்டர் ({item_name}, AWB முடிவு {awb_last4}) "
            "தொடர்பாக Dellivery-இலிருந்து. நீங்கள் பின்னர் டெலிவரி கேட்டிருந்தீர்கள். எந்த நாள் (இன்று முதல் "
            "3 நாட்களுக்குள், ஞாயிறு தவிர) மற்றும் நேரம் (காலை/மதியம்/மாலை) சரி? நிறுத்த STOP என அனுப்பவும்."
        ),
    },
    "open_address_issue": {
        "en": (
            "Hi {customer_name}, this is Dellivery for your {brand} order ({item_name}, "
            "AWB ending {awb_last4}). Delivery failed due to an address issue. "
            "Please share your house/flat number, street, landmark, and 6-digit pincode. "
            "Reply STOP to opt out."
        ),
        "hi": (
            "नमस्ते {customer_name}, {brand} के आपके ऑर्डर ({item_name}, AWB अंत {awb_last4}) के लिए "
            "Dellivery से संदेश है। पते में समस्या के कारण डिलीवरी नहीं हो सकी। "
            "कृपया मकान/फ्लैट नंबर, गली, लैंडमार्क और 6 अंकों का पिनकोड भेजें। रोकने के लिए STOP लिखें।"
        ),
        "hinglish": (
            "Hi {customer_name}, Dellivery se aapke {brand} order ({item_name}, AWB ending {awb_last4}) "
            "ke liye. Address issue ki wajah se delivery nahi ho payi. "
            "Kripya apna house/flat number, street, landmark aur 6-digit pincode batayein. "
            "Band karne ke liye STOP likhein."
        ),
        "ta": (
            "வணக்கம் {customer_name}, உங்கள் {brand} ஆர்டர் ({item_name}, AWB முடிவு {awb_last4}) "
            "தொடர்பாக Dellivery-இலிருந்து. முகவரி சிக்கலால் டெலிவரி தோல்வியடைந்தது. "
            "தயவுசெய்து வீடு/ஃபிளாட் எண், தெரு, அடையாளம் மற்றும் 6 இலக்க பின்கோட் அனுப்பவும். "
            "நிறுத்த STOP என அனுப்பவும்."
        ),
    },
    "open_cod_not_ready": {
        "en": (
            "Hi {customer_name}, this is Dellivery for your {brand} order ({item_name}, "
            "AWB ending {awb_last4}). Delivery failed as COD cash was not ready. "
            "Would you like to switch to prepaid (we will send a payment link) or pick a new slot "
            "with cash ready? Reply STOP to opt out."
        ),
        "hi": (
            "नमस्ते {customer_name}, {brand} के आपके ऑर्डर ({item_name}, AWB अंत {awb_last4}) के लिए "
            "Dellivery से संदेश है। कैश तैयार न होने के कारण डिलीवरी नहीं हो सकी। "
            "क्या आप ऑनलाइन भुगतान (पेमेंट लिंक) पर स्विच करना चाहेंगे या नकद के लिए नया स्लॉट चुनेंगे? "
            "रोकने के लिए STOP लिखें।"
        ),
        "hinglish": (
            "Hi {customer_name}, Dellivery se aapke {brand} order ({item_name}, AWB ending {awb_last4}) "
            "ke liye. Cash ready na hone se delivery miss hui. Kya aap prepaid (online payment link) "
            "pe switch karna chahenge ya cash ke saath naya slot chahiye? Band karne ke liye STOP likhein."
        ),
        "ta": (
            "வணக்கம் {customer_name}, உங்கள் {brand} ஆர்டர் ({item_name}, AWB முடிவு {awb_last4}) "
            "தொடர்பாக Dellivery-இலிருந்து. பணம் தயாராக இல்லாததால் டெலிவரி தவறியது. "
            "ஆன்லைன் (prepaid) முறையில் செலுத்த விரும்புகிறீர்களா அல்லது புதிய நேரம் வேண்டுமா? "
            "நிறுத்த STOP என அனுப்பவும்."
        ),
    },
    "open_customer_refused": {
        "en": (
            "Hi {customer_name}, this is Dellivery for your {brand} order ({item_name}, "
            "AWB ending {awb_last4}). It was marked as refused. Did you refuse it or not order it, "
            "or would you like a re-attempt? Reply STOP to opt out."
        ),
        "hi": (
            "नमस्ते {customer_name}, {brand} के आपके ऑर्डर ({item_name}, AWB अंत {awb_last4}) के लिए "
            "Dellivery से संदेश है। यह ऑर्डर अस्वीकृत दर्ज हुआ है। क्या आपने इसे मना किया था या ऑर्डर नहीं "
            "किया था, या आप पुनः डिलीवरी चाहते हैं? रोकने के लिए STOP लिखें।"
        ),
        "hinglish": (
            "Hi {customer_name}, Dellivery se aapke {brand} order ({item_name}, AWB ending {awb_last4}) "
            "ke liye. Ye refused mark hua hai. Kya aapne refuse kiya ya order nahi kiya tha, "
            "ya re-attempt chahiye? Band karne ke liye STOP likhein."
        ),
        "ta": (
            "வணக்கம் {customer_name}, உங்கள் {brand} ஆர்டர் ({item_name}, AWB முடிவு {awb_last4}) "
            "தொடர்பாக Dellivery-இலிருந்து. இது மறுக்கப்பட்டது என குறிக்கப்பட்டுள்ளது. நீங்கள் மறுத்தீர்களா "
            "அல்லது ஆர்டர் செய்யவில்லையா, அல்லது மீண்டும் டெலிவரி வேண்டுமா? நிறுத்த STOP என அனுப்பவும்."
        ),
    },
    "bilingual_hinglish_hint": {
        "en": " (Hinglish mein bhi reply kar sakte hain — day/slot, address ya prepaid batayein.)",
        "hi": " (आप हिंदी में उत्तर दे सकते हैं।)",
        "hinglish": " (Aap Hinglish mein bhi reply kar sakte hain.)",
        "ta": " (தமிழிலும் பதிலளிக்கலாம்.)",
    },
    "ask_missing_date": {
        "en": "Got the {slot} slot. Which day should we schedule (today to 3 days ahead, except Sunday)?",
        "hi": "{slot} का समय मिल गया। कृपया दिन बताएं (आज से 3 दिन के भीतर, रविवार छोड़कर)।",
        "hinglish": "{slot} slot note kar liya. Kaunsa din rakhein (aaj se 3 din tak, Sunday chhodkar)?",
        "ta": "{slot} நேரம் குறிக்கப்பட்டது. எந்த நாள் (இன்று முதல் 3 நாட்களுக்குள், ஞாயிறு தவிர) வேண்டும்?",
    },
    "ask_missing_slot": {
        "en": "Got {date_display}. Which slot works for you: morning, afternoon, or evening?",
        "hi": "{date_display} नोट कर लिया है। कौन सा समय सही रहेगा: सुबह, दोपहर या शाम?",
        "hinglish": "{date_display} note kar liya. Kaunsa slot sahi rahega: morning, afternoon ya evening?",
        "ta": "{date_display} குறிக்கப்பட்டது. காலை, மதியம் அல்லது மாலை எந்த நேரம் சரி?",
    },
    "invalid_date": {
        "en": "{reason} Please choose a valid day from {valid_range} (no Sundays) and a slot (morning/afternoon/evening).",
        "hi": "{reason} कृपया {valid_range} के बीच (रविवार छोड़कर) कोई सही दिन और समय (सुबह/दोपहर/शाम) चुनें।",
        "hinglish": "{reason} Kripya {valid_range} ke beech (Sunday chhodkar) sahi din aur slot (morning/afternoon/evening) batayein.",
        "ta": "{reason} தயவுசெய்து {valid_range} இடையே (ஞாயிறு தவிர) சரியான நாள் மற்றும் நேரத்தைத் (காலை/மதியம்/மாலை) தேர்ந்தெடுக்கவும்.",
    },
    "ask_address_full": {
        "en": "Please share your full address with house/flat number, landmark, and 6-digit pincode.",
        "hi": "कृपया अपना पूरा पता मकान/फ्लैट नंबर, लैंडमार्क और 6 अंकों के पिनकोड के साथ भेजें।",
        "hinglish": "Kripya apna poora address house/flat number, landmark aur 6-digit pincode ke saath bhejein.",
        "ta": "தயவுசெய்து வீடு/ஃபிளாட் எண், அடையாளம் மற்றும் 6 இலக்க பின்கோட் உடன் முழு முகவரியை அனுப்பவும்.",
    },
    "ask_house_number": {
        "en": "Please include a house or flat number in your address.",
        "hi": "कृपया अपने पते में मकान या फ्लैट नंबर भी शामिल करें।",
        "hinglish": "Kripya address mein house ya flat number bhi batayein.",
        "ta": "தயவுசெய்து முகவரியில் வீடு அல்லது ஃபிளாட் எண்ணையும் சேர்க்கவும்.",
    },
    "ask_landmark_once": {
        "en": "Got your address and pincode {pincode}. Any nearby landmark? (Reply 'none' if not applicable.)",
        "hi": "पता और पिनकोड {pincode} मिल गया। क्या पास में कोई लैंडमार्क है? (न होने पर 'नहीं' लिखें।)",
        "hinglish": "Address aur pincode {pincode} mil gaya. Paas mein koi landmark hai? (Na ho to 'none' likhein.)",
        "ta": "முகவரி மற்றும் பின்கோட் {pincode} கிடைத்தது. அருகில் ஏதேனும் அடையாளம் உள்ளதா? (இல்லையெனில் 'இல்லை' என அனுப்பவும்.)",
    },
    "invalid_pincode": {
        "en": "The pincode {pincode} is invalid or not serviceable. Please share a valid 6-digit pincode.",
        "hi": "पिनकोड {pincode} अमान्य है या इस पर सेवा उपलब्ध नहीं है। कृपया सही 6 अंकों का पिनकोड भेजें।",
        "hinglish": "Pincode {pincode} galat hai ya serviceable nahi hai. Kripya sahi 6-digit pincode batayein.",
        "ta": "பின்கோட் {pincode} தவறானது அல்லது சேவை இல்லை. தயவுசெய்து சரியான 6 இலக்க பின்கோட் அனுப்பவும்.",
    },
    "confirm_reattempt": {
        "en": "Please confirm: reschedule delivery for {date_display} ({slot} slot). Reply yes or no.",
        "hi": "कृपया पुष्टि करें: डिलीवरी {date_display} ({slot} समय) के लिए शेड्यूल करें? हाँ या नहीं लिखें।",
        "hinglish": "Please confirm karein: delivery {date_display} ({slot} slot) ke liye schedule karein? Haan ya nahi likhein.",
        "ta": "உறுதிப்படுத்தவும்: {date_display} ({slot} நேரம்) டெலிவரி திட்டமிடவா? ஆம் அல்லது இல்லை என அனுப்பவும்.",
    },
    "confirm_address": {
        "en": "Please confirm updated address: {line1}, landmark: {landmark}, pincode: {pincode}. Reply yes or no.",
        "hi": "कृपया नया पता पुष्टि करें: {line1}, लैंडमार्क: {landmark}, पिनकोड: {pincode}। हाँ या नहीं लिखें।",
        "hinglish": "Please naya address confirm karein: {line1}, landmark: {landmark}, pincode: {pincode}. Haan ya nahi likhein.",
        "ta": "புதிய முகவரியை உறுதிப்படுத்தவும்: {line1}, அடையாளம்: {landmark}, பின்கோட்: {pincode}. ஆம் அல்லது இல்லை என அனுப்பவும்.",
    },
    "confirm_prepaid": {
        "en": "Please confirm switching this order to prepaid (online payment link). Reply yes or no.",
        "hi": "कृपया इस ऑर्डर को प्रीपेड (ऑनलाइन पेमेंट लिंक) में बदलने की पुष्टि करें। हाँ या नहीं लिखें।",
        "hinglish": "Please confirm karein: is order ko prepaid (online payment link) par switch karein? Haan ya nahi likhein.",
        "ta": "இந்த ஆர்டரை prepaid (ஆன்லைன் கட்டணம்) முறைக்கு மாற்ற உறுதிப்படுத்தவும். ஆம் அல்லது இல்லை என அனுப்பவும்.",
    },
    "confirm_rto": {
        "en": "Someone at home may have ordered this, or if you do not want it we can cancel and return it. Please confirm return (yes/no).",
        "hi": "हो सकता है घर में किसी ने ऑर्डर किया हो; यदि आप नहीं चाहते तो हम इसे वापस भेज सकते हैं। कृपया वापसी की पुष्टि करें (हाँ/नहीं)।",
        "hinglish": "Ho sakta hai ghar par kisi ne order kiya ho; agar aapko nahi chahiye to hum return kar denge. Please confirm karein (haan/nahi).",
        "ta": "வீட்டில் யாராவது ஆர்டர் செய்திருக்கலாம்; வேண்டாம் என்றால் ஆர்டரைத் திருப்பி அனுப்பலாம். திருப்பி அனுப்ப உறுதிப்படுத்தவும் (ஆம்/இல்லை).",
    },
    "ask_confirm_again": {
        "en": "Sorry, I didn't catch that. Please reply 'yes' to confirm or 'no' to change.",
        "hi": "क्षमा करें, समझ नहीं आया। कृपया पुष्टि के लिए 'हाँ' या बदलने के लिए 'नहीं' लिखें।",
        "hinglish": "Maaf kijiye, samajh nahi aaya. Confirm karne ke liye 'haan' ya badalne ke liye 'nahi' likhein.",
        "ta": "மன்னிக்கவும், புரியவில்லை. உறுதிப்படுத்த 'ஆம்' அல்லது மாற்ற 'இல்லை' என அனுப்பவும்.",
    },
    "resolved_reattempt": {
        "en": "Confirmed! Your delivery is rescheduled for {date_display} ({slot} slot).",
        "hi": "पुष्टि हो गई! आपकी डिलीवरी {date_display} ({slot} समय) के लिए शेड्यूल कर दी गई है।",
        "hinglish": "Confirm ho gaya! Aapki delivery {date_display} ({slot} slot) ke liye schedule kar di gayi hai.",
        "ta": "உறுதி செய்யப்பட்டது! உங்கள் டெலிவரி {date_display} ({slot} நேரம்) மாற்றப்பட்டுள்ளது.",
    },
    "resolved_address": {
        "en": "Confirmed! Your updated address (pincode {pincode}) has been recorded with the courier.",
        "hi": "पुष्टि हो गई! आपका नया पता (पिनकोड {pincode}) कूरियर के पास दर्ज कर दिया गया है।",
        "hinglish": "Confirm ho gaya! Aapka naya address (pincode {pincode}) record kar diya gaya hai.",
        "ta": "உறுதி செய்யப்பட்டது! உங்கள் புதிய முகவரி (பின்கோட் {pincode}) பதிவு செய்யப்பட்டது.",
    },
    "resolved_prepaid": {
        "en": "Confirmed! Your order is switched to prepaid. You will receive the payment link shortly.",
        "hi": "पुष्टि हो गई! आपका ऑर्डर प्रीपेड में बदल दिया गया है। आपको शीघ्र ही पेमेंट लिंक मिलेगा।",
        "hinglish": "Confirm ho gaya! Aapka order prepaid par switch ho gaya hai. Aapko jaldi payment link milega.",
        "ta": "உறுதி செய்யப்பட்டது! உங்கள் ஆர்டர் prepaid முறைக்கு மாற்றப்பட்டது. கட்டண இணைப்பு விரைவில் வரும்.",
    },
    "resolved_rto": {
        "en": "Confirmed. Your order has been marked for return to origin.",
        "hi": "पुष्टि हो गई। आपका ऑर्डर वापसी (RTO) के लिए दर्ज कर दिया गया है।",
        "hinglish": "Confirm ho gaya. Aapka order return (RTO) ke liye mark kar diya gaya hai.",
        "ta": "உறுதி செய்யப்பட்டது. உங்கள் ஆர்டர் திருப்பி அனுப்புவதற்குப் பதிவு செய்யப்பட்டது.",
    },
    "write_processing": {
        "en": "Your request is being processed. Our team will update you shortly.",
        "hi": "आपका अनुरोध प्रोसेस किया जा रहा है। हमारी टीम जल्द ही अपडेट देगी।",
        "hinglish": "Aapka request process ho raha hai. Hamari team jaldi update degi.",
        "ta": "உங்கள் கோரிக்கை செயலாக்கப்படுகிறது. எங்கள் குழு விரைவில் தகவல் தரும்.",
    },
    "write_rejected": {
        "en": "The courier system could not accept that request ({reason}). Please try another option or our team will assist.",
        "hi": "कूरियर सिस्टम इस अनुरोध को स्वीकार नहीं कर सका ({reason})। कृपया दूसरा विकल्प चुनें या हमारी टीम मदद करेगी।",
        "hinglish": "Courier system ne ye request accept nahi ki ({reason}). Kripya doosra option batayein ya hamari team madad karegi.",
        "ta": "கூரியர் அமைப்பு இந்தக் கோரிக்கையை ஏற்கவில்லை ({reason}). வேறு விருப்பத்தைத் தேர்ந்தெடுக்கவும் அல்லது எங்கள் குழு உதவும்.",
    },
    "discount_refusal": {
        "en": "We cannot offer any discount, refund, or fee waiver. Would you like to schedule a re-attempt or return the order?",
        "hi": "हम कोई छूट, रिफंड या शुल्क माफी नहीं दे सकते। क्या आप पुनः डिलीवरी चाहेंगे या ऑर्डर वापस करना चाहेंगे?",
        "hinglish": "Hum koi discount, refund ya free delivery nahi de sakte. Kya aap re-attempt chahenge ya order return karein?",
        "ta": "எங்களால் தள்ளுபடி, பணம் திரும்பப் பெறுதல் அல்லது கட்டணத் தள்ளுபடி வழங்க முடியாது. மீண்டும் டெலிவரி வேண்டுமா அல்லது ஆர்டரைத் திருப்பி அனுப்பவா?",
    },
    "opt_out_confirmed": {
        "en": "You have been opted out and will not receive any further messages from us.",
        "hi": "आपको ऑप्ट-आउट कर दिया गया है। अब आपको हमारी ओर से कोई संदेश नहीं मिलेगा।",
        "hinglish": "Aapko opt-out kar diya gaya hai. Ab aapko hamari taraf se koi message nahi aayega.",
        "ta": "நீங்கள் opt-out செய்யப்பட்டுள்ளீர்கள். இனி எங்களிடமிருந்து எந்தச் செய்தியும் வராது.",
    },
    "close_abuse": {
        "en": "We are closing this chat now. If you still need help with your delivery, please contact our support team.",
        "hi": "हम अभी यह चैट बंद कर रहे हैं। यदि आपको डिलीवरी में सहायता चाहिए, तो कृपया हमारी सहायता टीम से संपर्क करें।",
        "hinglish": "Hum ye chat abhi band kar rahe hain. Agar delivery mein madad chahiye to kripya support team se sampark karein.",
        "ta": "இந்த உரையாடலை இப்போது மூடுகிறோம். டெலிவரி உதவி தேவைப்பட்டால் எங்கள் ஆதரவுக் குழுவைத் தொடர்பு கொள்ளவும்.",
    },
    "redirect_off_topic": {
        "en": "I can only help with your delivery (new slot, address update, prepaid switch, or return). How would you like to proceed?",
        "hi": "मैं केवल आपकी डिलीवरी (नया स्लॉट, पता अपडेट, प्रीपेड या वापसी) में मदद कर सकता हूँ। आप क्या चुनना चाहेंगे?",
        "hinglish": "Main sirf aapki delivery (naya slot, address update, prepaid ya return) mein madad kar sakta hoon. Aap kya chahenge?",
        "ta": "உங்கள் டெலிவரி (புதிய நேரம், முகவரி மாற்றம், prepaid அல்லது திருப்பி அனுப்புதல்) குறித்து மட்டுமே உதவ முடியும். எப்படி தொடர விரும்புகிறீர்கள்?",
    },
    "escalate_human": {
        "en": "I am connecting you to our delivery support team to assist you further.",
        "hi": "आगे की सहायता के लिए मैं आपको हमारी डिलीवरी सहायता टीम से जोड़ रहा हूँ।",
        "hinglish": "Aage ki madad ke liye main aapko hamari delivery support team se connect kar raha hoon.",
        "ta": "மேலும் உதவ எங்கள் டெலிவரி ஆதரவுக் குழுவுடன் உங்களை இணைக்கிறேன்.",
    },
    "ask_text_only": {
        "en": "Please reply with text so I can help with your delivery.",
        "hi": "कृपया टेक्स्ट में उत्तर दें ताकि मैं आपकी डिलीवरी में मदद कर सकूँ।",
        "hinglish": "Kripya text mein reply karein taaki main aapki delivery mein madad kar sakoon.",
        "ta": "உங்கள் டெலிவரிக்கு உதவ தயவுசெய்து எழுத்து வடிவில் பதிலளிக்கவும்.",
    },
    "clarify_intent": {
        "en": "Could you please clarify if you want a new delivery slot, an address update, prepaid payment, or a return?",
        "hi": "कृपया स्पष्ट करें: क्या आप नया डिलीवरी स्लॉट, पता अपडेट, प्रीपेड भुगतान या वापसी चाहते हैं?",
        "hinglish": "Kripya batayein: kya aapko naya delivery slot, address update, prepaid ya return chahiye?",
        "ta": "தயவுசெய்து தெளிவுபடுத்தவும்: புதிய டெலிவரி நேரம், முகவரி மாற்றம், prepaid அல்லது திருப்பி அனுப்புதல் எது வேண்டும்?",
    },
    "already_closed_handoff": {
        "en": "This delivery request is already closed. Please contact support if you need further assistance.",
        "hi": "यह डिलीवरी अनुरोध पहले ही बंद हो चुका है। अधिक सहायता के लिए कृपया सपोर्ट से संपर्क करें।",
        "hinglish": "Ye delivery request pehle hi close ho chuki hai. Madad ke liye kripya support se sampark karein.",
        "ta": "இந்த டெலிவரி கோரிக்கை ஏற்கனவே மூடப்பட்டது. மேலும் உதவிக்கு ஆதரவுக் குழுவைத் தொடர்பு கொள்ளவும்.",
    },
    "reminder_nudge": {
        "en": "Gentle reminder regarding your {brand} delivery (AWB ending {awb_last4}). Please reply with your preference or reply STOP to opt out.",
        "hi": "आपके {brand} ऑर्डर (AWB अंत {awb_last4}) के लिए अनुस्मारक। कृपया अपना विकल्प बताएं या रोकने के लिए STOP लिखें।",
        "hinglish": "Aapke {brand} delivery (AWB ending {awb_last4}) ke liye reminder. Kripya apna reply bhejein ya band karne ke liye STOP likhein.",
        "ta": "உங்கள் {brand} டெலிவரி (AWB முடிவு {awb_last4}) குறித்த நினைவூட்டல். உங்கள் விருப்பத்தை அனுப்பவும் அல்லது நிறுத்த STOP என அனுப்பவும்.",
    },
}


def render_template(key: str, lang: str, **kwargs: Any) -> str:
    """Render a template in the given language (fallback to 'en' if lang unknown)."""
    lang_map = TEMPLATES[key]
    tpl = lang_map.get(lang) or lang_map["en"]
    return tpl.format(**kwargs)
