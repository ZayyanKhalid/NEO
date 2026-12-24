"""Plain-language patient summaries from fixed, reviewed templates. No free text generation, no diagnosis, no medicines advice.

The Urdu and Roman Urdu wording has NOT yet been checked by a professional medical translator.
"""
TERMS = [
    {"en": ("MRI", "A scan that uses magnets to take pictures of the brain. It does not use X-rays."), "ur": ("ایم آر آئی", "مقناطیس کی مدد سے دماغ کی تصویریں لینے والا اسکین۔ اس میں ایکس رے استعمال نہیں ہوتیں۔"),
     "roman_ur": ("MRI", "Magnet ki madad se dimagh ki tasveerein lene wala scan. Is mein X-ray istemal nahin hoti.")},
    {"en": ("Lesion", "An area that looks different from the tissue around it. It can have many causes."), "ur": ("متاثرہ حصہ", "ایسا حصہ جو آس پاس کے حصے سے مختلف نظر آئے۔ اس کی کئی وجوہات ہو سکتی ہیں۔"),
     "roman_ur": ("Lesion", "Aisa hissa jo aas paas ke hisse se mukhtalif nazar aaye. Is ki kai wajoohat ho sakti hain.")},
    {"en": ("Edema", "Swelling caused by extra fluid."), "ur": ("سوجن", "اضافی پانی جمع ہونے سے ہونے والی سوجن۔"), "roman_ur": ("Edema (soojan)", "Izafi pani jama hone se hone wali soojan.")},
    {"en": ("Follow-up scan", "Another scan later on, to see whether anything has changed."), "ur": ("دوبارہ اسکین", "کچھ عرصے بعد دوسرا اسکین، تاکہ دیکھا جا سکے کہ کوئی تبدیلی آئی ہے یا نہیں۔"),
     "roman_ur": ("Follow-up scan", "Kuch arsay baad doosra scan, taake dekha ja sake ke koi tabdeeli aayi hai ya nahin.")},
]


def summary(n: int) -> dict:
    many = n > 1
    return {
        "en": [f"Your doctor has reviewed your brain scan. {'It shows ' + str(n) + (' areas' if many else ' area') + ' that need' + ('' if many else 's') + ' more attention.' if n else 'No area needing more attention was marked on this scan.'}",
               "A scan alone cannot show the exact cause. Your doctor will explain what other tests may be needed.",
               "Please go to every follow-up visit, even if you feel better. Follow-up helps your doctor see changes early.",
               "Do not start, stop or change any medicine without speaking to your doctor.",
               "Go to the nearest hospital straight away if you have a severe headache, repeated vomiting, a fit, new weakness, confusion or trouble seeing."],
        "ur": [f"آپ کے ڈاکٹر نے آپ کے دماغ کا اسکین دیکھ لیا ہے۔ {'اس میں ' + str(n) + (' حصے ایسے ہیں جن' if many else ' حصہ ایسا ہے جس') + ' پر مزید توجہ کی ضرورت ہے۔' if n else 'اس اسکین میں کسی ایسے حصے کی نشاندہی نہیں ہوئی جس پر مزید توجہ کی ضرورت ہو۔'}",
               "صرف اسکین سے اصل وجہ معلوم نہیں ہو سکتی۔ آپ کے ڈاکٹر بتائیں گے کہ مزید کون سے ٹیسٹ ضروری ہو سکتے ہیں۔",
               "طبیعت بہتر لگے تب بھی ہر معائنے پر ضرور جائیں۔ اس سے ڈاکٹر کو تبدیلی جلد معلوم ہو جاتی ہے۔",
               "ڈاکٹر سے بات کیے بغیر کوئی دوا شروع، بند یا تبدیل نہ کریں۔",
               "شدید سر درد، بار بار الٹی، دورہ، نئی کمزوری، الجھن یا نظر کا مسئلہ ہو تو فوراً قریبی ہسپتال جائیں۔"],
        "roman_ur": [f"Aap ke doctor ne aap ke dimagh ka scan dekh liya hai. {'Is mein ' + str(n) + (' hisse aise hain jin' if many else ' hissa aisa hai jis') + ' par mazeed tawajjo ki zaroorat hai.' if n else 'Is scan mein kisi aise hisse ki nishandahi nahin hui jis par mazeed tawajjo ki zaroorat ho.'}",
                     "Sirf scan se asal wajah maloom nahin ho sakti. Aap ke doctor batayenge ke mazeed kaun se test zaroori ho sakte hain.",
                     "Tabiyat behtar lage tab bhi har muainay par zaroor jayen. Is se doctor ko tabdeeli jald maloom ho jati hai.",
                     "Doctor se baat kiye baghair koi dawa shuru, band ya tabdeel na karein.",
                     "Shadeed sar dard, baar baar ulti, daura, nayi kamzori, uljhan ya nazar ka masla ho to foran qareebi hospital jayen."],
    }
