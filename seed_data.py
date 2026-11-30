"""Curated Phase-1 seed entries for VIRASAT Cultural Heritage Archive."""

from datetime import datetime, timedelta, timezone

_BASE_TIME = datetime(2026, 10, 15, 10, 0, tzinfo=timezone.utc)


def _ts(days_ago: int) -> str:
    return (_BASE_TIME - timedelta(days=days_ago)).isoformat()


SEED_POSTS = [
    {
        "id": "seed-jk-dogri-geet",
        "state_slug": "jammu-kashmir",
        "culture_category": "Folk Songs & Poetry",
        "sub_region_or_dialect": "Dogri",
        "title": "Bhaakh — Unaccompanied Mountain Chorus of Duggar",
        "story_text": (
            "In the Kandi hills and Chenab belt of Jammu, elders gather on terraced courtyards at dusk to sing Bhaakh — "
            "a high-pitched, polyphonic folk form sung without instruments. One lead voice lifts the opening alaap while "
            "two or three companions hold a resonant harmonic drone that echoes across the valley:\n\n"
            "\"Chann charheya te taareyan chhaddeya aasra, pardesiya ghar aa ve...\"\n"
            "As the moon rises and the stars keep vigil, the song calls travelers home before the winter mist settles."
        ),
        "english_translation": (
            "Bhaakh (polyphonic folk singing without percussion) captures longing, seasonal migration, and Duggar "
            "pastoral life. Literally: 'The moon has risen and the stars lend their shelter; O traveler, return home.' "
            "Cultural Note: Recognized as a signature vocal tradition of the Jammu hills, traditionally passed down orally across generations."
        ),
        "contributor_name": "Meera Jamwal",
        "contributor_email": "seed-archive@virasat.local",
        "image_data_url": "",
        "audio_data_url": "",
        "appreciations": 18,
        "created_at": _ts(14),
        "updated_at": None,
    },
    {
        "id": "seed-jk-kashmiri-waakh",
        "state_slug": "jammu-kashmir",
        "culture_category": "Proverbs & Oral Wisdom",
        "sub_region_or_dialect": "Kashmiri",
        "title": "Lal Ded's Vaakh & Winter Kangri Wisdom",
        "story_text": (
            "During Chillai Kalan — the forty harshest days of Kashmiri winter — grandmothers around the samovar recite "
            "verses of Lal Ded alongside everyday proverbs about patience and community warmth:\n\n"
            "\"Aayis te gayis, panunuy paan maayi\" — We come and we go, yet compassion is the only hearth that endures.\n"
            "And when sharing noon chai (salted pink tea) with neighbors during heavy snowfall, elders say: "
            "\"Gaamukas myul chhu barfas manz taap\" — A neighbor's kindness is sunlight in the snow."
        ),
        "english_translation": (
            "Vaakh (four-line mystic verse in Kashmiri) and winter proverbs centered around the samovar (traditional copper tea kettle) "
            "and Chillai Kalan (the 40-day peak winter period). Emphasizes hospitality and shared resilience in Kashmir Valley."
        ),
        "contributor_name": "Tariq Ahmad Dar",
        "contributor_email": "seed-archive@virasat.local",
        "image_data_url": "",
        "audio_data_url": "",
        "appreciations": 24,
        "created_at": _ts(11),
        "updated_at": None,
    },
    {
        "id": "seed-pb-heer-qissa",
        "state_slug": "punjab",
        "culture_category": "Folk Tales & Legends",
        "sub_region_or_dialect": "Majhi",
        "title": "Waris Shah's Heer — Courtyard Recitation Tradition",
        "story_text": (
            "Before radio reached rural Punjab, village reciters (qissago) performed Waris Shah's Heer in open sath "
            "gatherings under the banyan tree. Listeners sat on woven manjis (charpais), swaying to the rhythmic baint meter:\n\n"
            "\"Awwal hamd Khuda da wird kariye, ishq kita su jag da mool miyan...\"\n"
            "Every pause was greeted with 'Wah! Kya baat!' as the narrator wove music, moral reflection, and vivid Punjabi idiom."
        ),
        "english_translation": (
            "Opening invocation of Waris Shah's classic 18th-century Punjabi Qissa (epic ballad) recited in baint meter: "
            "'First let us praise the Creator, who made love the very root of this universe.' "
            "Cultural Note: Sath (village common courtyard) recitations preserved classical Punjabi vocabulary across generations."
        ),
        "contributor_name": "Harpreet Singh Gill",
        "contributor_email": "seed-archive@virasat.local",
        "image_data_url": "",
        "audio_data_url": "",
        "appreciations": 31,
        "created_at": _ts(9),
        "updated_at": None,
    },
    {
        "id": "seed-pb-phulkari-craft",
        "state_slug": "punjab",
        "culture_category": "Traditional Crafts & Cuisine",
        "sub_region_or_dialect": "Malwai",
        "title": "Trinjan & Bagh Phulkari — Songs Stitched in Silk",
        "story_text": (
            "In Malwa villages, young women and elders once gathered in the Trinjan (spinning circle) by lantern light to "
            "embroider Bagh Phulkari shawls on hand-spun khaddar using untwisted pat silk thread. While their needles counted "
            "threads from the reverse side of the cloth, they sang Boliyan wishing joy and prosperity on the bride:\n\n"
            "\"Kadhdiyan phulkariyan naal chaavan de, rang bharein rab sabhna raahan de.\""
        ),
        "english_translation": (
            "Bagh ('garden', dense geometric Phulkari embroidery) crafted in a Trinjan (communal women's spinning and embroidery gathering) "
            "using pat (floss silk) on khaddar (handloom cotton). The couplet translates to: 'With deep affection we embroider these floral shawls; "
            "may the Divine fill every path with color.'"
        ),
        "contributor_name": "Gurleen Kaur Sidhu",
        "contributor_email": "seed-archive@virasat.local",
        "image_data_url": "",
        "audio_data_url": "",
        "appreciations": 27,
        "created_at": _ts(6),
        "updated_at": None,
    },
    {
        "id": "seed-hp-kullu-dussehra",
        "state_slug": "himachal-pradesh",
        "culture_category": "Festivals & Rituals",
        "sub_region_or_dialect": "Kullvi",
        "title": "Devta Rath Procession & Narsingha Echoes in Kullu",
        "story_text": (
            "Every autumn, over two hundred village deities (Devtas) travel down steep pine trails in decorated palanquins "
            "(raths) toward Dhalpur Maidan for Kullu Dussehra. Preceded by musicians blowing curved brass Narsingha horns, "
            "karnals, and rhythmic dhol-nagara beats, each village carries its own oral chronicle (bhartha) of how their Devta "
            "protected harvests and mountain passes."
        ),
        "english_translation": (
            "An oral tradition around Kullu Dussehra, where village Devtas (local deities) arrive on wooden raths (ceremonial palanquins) "
            "accompanied by Narsingha (curved S-shaped brass horn) and karnal trumpets. Each procession keeps alive centuries-old "
            "community alliances across Kullu Valley."
        ),
        "contributor_name": "Vikram Thakur",
        "contributor_email": "seed-archive@virasat.local",
        "image_data_url": "",
        "audio_data_url": "",
        "appreciations": 22,
        "created_at": _ts(4),
        "updated_at": None,
    },
    {
        "id": "seed-hp-kangri-jhanjhoti",
        "state_slug": "himachal-pradesh",
        "culture_category": "Folk Songs & Poetry",
        "sub_region_or_dialect": "Kangri",
        "title": "Chamba-Kangra 'Chhana' & Spring Rains Ballad",
        "story_text": (
            "When pre-monsoon clouds gather over the Dhauladhar range, farmers in Kangra hum soft mountain melodies about "
            "distant loved ones, cool springs (baolis), and green terraced fields:\n\n"
            "\"Dhauladhar deyan barfan pighliyan, chashme phutte thande thande paani...\n"
            "Chithiyan likhdiyan amma bholi, pardesa te aa ja ghar jaani.\"\n"
            "The song reminds younger generations of the stone step-wells (baolis) cared for communally by every hamlet."
        ),
        "english_translation": (
            "'The snows of the Dhauladhar have begun to melt, and cool springs burst forth with fresh water; "
            "your gentle mother writes letters calling you home from distant lands.' "
            "Cultural Note: Baolis (traditional stone-carved hillside water springs) are central to Kangri folk songs and village life."
        ),
        "contributor_name": "Anjali Katoch",
        "contributor_email": "seed-archive@virasat.local",
        "image_data_url": "",
        "audio_data_url": "",
        "appreciations": 19,
        "created_at": _ts(2),
        "updated_at": None,
    },
]

SEED_COMMENTS = [
    {
        "id": "seed-comment-1",
        "post_id": "seed-jk-dogri-geet",
        "author_name": "Raghav Sharma",
        "author_email": "seed-archive@virasat.local",
        "text": "In Udhampur and Ramnagar hills, Bhaakh is also sung during post-harvest autumn nights — especially beautiful around Basantgarh!",
        "created_at": _ts(10),
    },
    {
        "id": "seed-comment-2",
        "post_id": "seed-hp-kullu-dussehra",
        "author_name": "Neha Negi",
        "author_email": "seed-archive@virasat.local",
        "text": "In Kinnaur we have a similar tradition of Devta rath processions during Phulaich (the festival of flowers) in autumn.",
        "created_at": _ts(3),
    },
]
