import pytest

from nex.commands import parse

CASES = {
    # next
    "Next.": ("next", None), "lanjut": ("next", None), "Oke, lanjut!": ("next", None),
    "next slide": ("next", None), "slide selanjutnya": ("next", None), "lanjut ke slide selanjutnya": ("next", None),
    "kita lanjut": ("next", None), "Next, next.": ("next", None),
    # removed after live tests: "lanjutkan", "slide berikutnya" (and on the undo side "batalkan", "salah slide")
    "lanjutkan": None, "Lanjutkan.": None, "slide berikutnya": None, "lanjut ke slide berikutnya": None,
    # previous
    "Back": ("prev", None), "balik": ("prev", None), "previous slide": ("prev", None),
    "slide sebelumnya": ("prev", None), "kembali ke slide sebelumnya": ("prev", None),
    # go to slide
    "Slide 2.": ("goto", 2), "slide dua": ("goto", 2), "slide ke-5": ("goto", 5),
    "go to slide twelve": ("goto", 12), "Slide 10": ("goto", 10), "slide dua belas": ("goto", 12),
    "back to slide 3": ("goto", 3), "balik ke slide dua": ("goto", 2), "slide 15": ("goto", 15),
    "kembali ke slide 3": ("goto", 3),
    # first / last slide (from the progress deck)
    "slide pertama": ("goto", 1), "first slide": ("goto", 1), "kembali ke slide pertama": ("goto", 1),
    "slide terakhir": ("last", None), "last slide": ("last", None), "the last slide": ("last", None),
    "ke slide terakhir": ("last", None),
    # pause / resume by voice were removed (misheard in real talks): only the Jeda button pauses
    "stop": None, "Stop.": None, "berhenti": None, "oke berhenti": None,
    "mulai": None, "Mulai!": None, "kita mulai": None,
    # "prev" was removed (Whisper writes it as "spec", "press"); "previous" stays
    "prev": None, "previous": ("prev", None),
    # small ASR slips (fuzzy match)
    "lanjud": ("next", None), "bali": ("prev", None), "slaid tiga": ("goto", 3),
    # silence / non-commands
    "slide": None, "": None, "selamat pagi": None, "terima kasih": None, "slide nol": None, "oke": None,
    "dua": None, "lanjut dua": None, "next back": None,
    # Indonesian ordinals ("slide kedua") and English numbers; English ordinals were removed
    "slide kedua": ("goto", 2), "slide ketiga": ("goto", 3), "slide keempat": ("goto", 4),
    "slide kedua belas": ("goto", 12), "slide nomor tiga": ("goto", 3), "slide three": ("goto", 3),
    "Slide four.": ("goto", 4), "slide thirteen": ("goto", 13), "slide number five": ("goto", 5),
    "third slide": None, "go to the fifth slide": None, "the second slide": None,
    # Indonesian-mode Whisper spellings of an English number right after "slide"
    "slide tri": ("goto", 3), "slide tree": ("goto", 3), "slide for": ("goto", 4), "slide to": ("goto", 2),
    # ordinals and those spellings without "slide" are speech
    "kedua": None, "yang ketiga": None, "third": None, "the second one": None, "tree": None,
}

# Phrases presenters say mid-explanation and then pause after. Every one of these used to change
# the slide; in a real talk none of them may.
IN_TALK = [
    "for the second time", "the third point is", "kedua slide ini", "slide ketiga tadi", "slide for you",
    "dan selanjutnya", "yang berikutnya", "langkah berikutnya", "selanjutnya", "berikutnya",
    "kita kembali", "kembali ke topik", "kembali", "sebelumnya", "balik lagi", "next step", "next time",
    "maju ke depan", "mundur sedikit", "di slide dua tadi", "slide tiga tadi", "tadi di slide 5 kita lihat",
    "the next topic is speech recognition", "kita kembali ke pembahasan awal tadi",
    "pertama kedua dan selanjutnya kita bahas fitur",
    "pertama", "yang terakhir", "terakhir", "mulai dari awal", "berhenti sebentar",
    "stop motion", "berhenti di slide 3", "last time", "first step",
]


@pytest.mark.parametrize("text,want", CASES.items())
def test_parse(text, want):
    assert parse(text) == want


@pytest.mark.parametrize("text", IN_TALK)
def test_explanation_phrases_never_move_the_slide(text):
    assert parse(text) is None


# --- Shortcut tests --------------------------------------------------------

SHORTCUT_CASES_PPT = {
    "layar hitam": ("shortcut", "blackout"),
    "black screen": ("shortcut", "blackout"),
    "layar putih": ("shortcut", "whiteout"),
    "white screen": ("shortcut", "whiteout"),
    "whiteout": ("shortcut", "whiteout"),
    # removed after live tests: the word "blackout" (rarely recognised), laser, pen, and exit (Escape
    # ends the slide show)
    "blackout": None, "laser": None, "laser pointer": None, "pena": None, "pen": None, "ink": None,
    "keluar presentasi": None, "exit slideshow": None, "keluar": None,
}


@pytest.mark.parametrize("text,want", SHORTCUT_CASES_PPT.items())
def test_shortcut_parse_powerpoint(text, want):
    assert parse(text, profile="powerpoint") == want


def test_shortcut_disabled():
    assert parse("layar putih", profile="powerpoint", disabled_shortcuts=("whiteout",)) is None


def test_shortcut_disabled_blackout():
    assert parse("layar hitam", profile="powerpoint", disabled_shortcuts=("blackout",)) is None


def test_canva_has_no_whiteout():
    assert parse("layar putih", profile="canva") is None


def test_canva_has_no_laser():
    assert parse("laser", profile="canva") is None


def test_canva_has_blackout():
    assert parse("layar hitam", profile="canva") == ("shortcut", "blackout")


@pytest.mark.parametrize("profile", ["canva", "powerpoint", "google_slides"])
def test_no_profile_has_exit_or_blackout_word(profile):
    for text in ("keluar", "keluar presentasi", "exit present", "exit slideshow", "exit presentation", "blackout"):
        assert parse(text, profile=profile) is None


def test_google_slides_has_whiteout():
    assert parse("layar putih", profile="google_slides") == ("shortcut", "whiteout")
    assert parse("white screen", profile="google_slides") == ("shortcut", "whiteout")


def test_google_slides_has_blackout():
    assert parse("layar hitam", profile="google_slides") == ("shortcut", "blackout")
    assert parse("black screen", profile="google_slides") == ("shortcut", "blackout")


def test_google_slides_has_no_laser():
    assert parse("laser", profile="google_slides") is None
    assert parse("pena", profile="google_slides") is None


def test_nav_commands_take_priority_over_shortcuts():
    """Navigation words like 'next', 'back' must still be navigation, not shortcuts."""
    assert parse("lanjut", profile="powerpoint") == ("next", None)
    assert parse("balik", profile="powerpoint") == ("prev", None)
    assert parse("slide 3", profile="powerpoint") == ("goto", 3)


SHORTCUT_IN_TALK = [
    "kita lihat layar hitam di sebelah kiri",
    "warna putih dan hitam",
    "exit the building",
    "tolong ambil pena dari meja",
    "laser bisa digunakan untuk presentasi",
]


@pytest.mark.parametrize("text", SHORTCUT_IN_TALK)
def test_shortcut_phrases_in_speech_do_not_trigger(text):
    assert parse(text, profile="powerpoint") is None


# --- Undo ("batal") ----------------------------------------------------------

UNDO_CASES = [
    "batal", "Batal!", "undo", "Undo.", "oke batal", "tolong undo",
    # small ASR slips (fuzzy match)
    "batall", "batalin",
]

# "salah" is everyday speech ("salah satu", quiz answers), and "batal" inside a sentence is speech too
UNDO_IN_TALK = [
    "salah", "salah satu", "salah satu contohnya", "jawabannya salah", "itu salah", "salah dua",
    "acaranya batal karena hujan", "rapatnya batal", "jangan batal", "batal lanjut", "batal ke slide 3",
    "undo the change", "slide salah satu", "salah lanjut",
    # removed after live tests
    "batalkan", "Batalkan.", "ya batalkan", "salah slide", "slide salah", "oke salah slide",
    # real words close to "batal" that must not be fuzzy-matched into it
    "fatal", "natal", "batas", "bantal",
]


@pytest.mark.parametrize("text", UNDO_CASES)
def test_undo_parse(text):
    assert parse(text) == ("undo", None)


@pytest.mark.parametrize("text", UNDO_IN_TALK)
def test_undo_words_in_speech_do_nothing(text):
    assert parse(text) is None


def test_undo_does_not_steal_nearby_commands():
    """Fuzzy matching must keep balik/lanjut apart from batal."""
    for text, want in {"balik": ("prev", None), "bali": ("prev", None), "lanjut": ("next", None),
                       "lanjud": ("next", None), "mundur": None}.items():
        assert parse(text) == want


# --- Wake word ("NEX ...") ---------------------------------------------------
# With the wake word on, only utterances that start with NEX are commands.

WAKE_CASES = {
    "nex lanjut": ("next", None), "NEX, lanjut!": ("next", None), "Nex next.": ("next", None),
    "nex balik": ("prev", None), "nex slide empat": ("goto", 4), "nex slide 4": ("goto", 4),
    "nex slide terakhir": ("last", None), "nex kembali ke slide pertama": ("goto", 1),
    "nex next slide": ("next", None), "nex lanjud": ("next", None),  # fuzzy still works after NEX
    # how Whisper spells NEX
    "neks lanjut": ("next", None), "necks, lanjut": ("next", None), "nexs slide dua": ("goto", 2),
    # "next" is both a spelling of NEX and a NEXT command word: the first one is the wake word
    "next lanjut": ("next", None), "Next, next.": ("next", None), "next slide 4": ("goto", 4),
    "next balik": ("prev", None), "next next slide": ("next", None),
    # fillers before the wake word
    "oke nex lanjut": ("next", None), "Ya, NEX, slide dua.": ("goto", 2), "hei nex balik": ("prev", None),
    "oke, nex, oke lanjut": ("next", None),
}

WAKE_NONE = [
    # no wake word
    "lanjut", "balik", "slide 4", "slide terakhir", "Oke, lanjut!",
    # bare "next" is only the wake word, nothing is left to do
    "next", "Next.", "next slide", "oke next",
    # wake word alone, or followed by speech
    "nex", "NEX.", "oke nex", "nex selamat pagi", "nex kembali ke topik", "nex next step",
    "nex lanjut dua", "next time", "next step",
    # NEX / next in the middle or at the end of a sentence
    "lanjut nex", "kita lihat nex lanjut", "the next topic is speech recognition", "the next slide",
    "di slide dua tadi nex", "kita lanjut next",
    # sounds-alike words that are not accepted as NEX
    "nexus lanjut", "nek lanjut", "neck lanjut",
]


@pytest.mark.parametrize("text,want", WAKE_CASES.items())
def test_wake_word_commands(text, want):
    assert parse(text, wake_word=True) == want


@pytest.mark.parametrize("text", WAKE_NONE)
def test_wake_word_required(text):
    assert parse(text, wake_word=True) is None


@pytest.mark.parametrize("text,want", CASES.items())
def test_wake_word_prefix_keeps_every_command(text, want):
    assert parse("nex " + text, wake_word=True) == want


@pytest.mark.parametrize("text", [t for t in CASES if not t.lower().startswith("next")])
def test_wake_word_on_ignores_commands_without_nex(text):
    assert parse(text, wake_word=True) is None


@pytest.mark.parametrize("text", IN_TALK + SHORTCUT_IN_TALK)
def test_wake_word_explanation_phrases_stay_speech(text):
    assert parse(text, wake_word=True) is None
    assert parse("nex " + text, wake_word=True) is None


def test_wake_word_off_is_unchanged():
    assert parse("lanjut", wake_word=False) == ("next", None)
    assert parse("next", wake_word=False) == ("next", None)
    assert parse("slide 4", wake_word=False) == ("goto", 4)


def test_wake_word_shortcuts():
    assert parse("nex layar hitam", wake_word=True) == ("shortcut", "blackout")
    assert parse("next layar putih", wake_word=True) == ("shortcut", "whiteout")
    assert parse("layar hitam", wake_word=True) is None
    assert parse("nex laser", wake_word=True) is None
    assert parse("nex layar hitam", disabled_shortcuts=("blackout",), wake_word=True) is None
    assert parse("nex layar putih", profile="canva", wake_word=True) is None
    assert parse("nex layar putih", profile="google_slides", wake_word=True) == ("shortcut", "whiteout")


def test_wake_word_has_no_pause_or_resume():
    for text in ("nex berhenti", "NEX, stop.", "nex mulai", "oke nex mulai", "berhenti", "stop", "mulai"):
        assert parse(text, wake_word=True) is None


@pytest.mark.parametrize("text,want", [
    ("nex batal", ("undo", None)), ("NEX, undo.", ("undo", None)), ("oke nex batal", ("undo", None)),
    ("batal", None), ("salah slide", None), ("nex acaranya batal", None),
])
def test_undo_with_wake_word(text, want):
    """Undo follows the wake-word rule like every other command."""
    assert parse(text, wake_word=True) == want
