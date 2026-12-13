import assets


def test_manifest_complete():
    for sp, (uid, author, title, action, h) in assets.MODELS.items():
        assert len(uid) == 32 and author and title and action and h > 0


def test_credits_mention_author_and_license():
    c = assets.credits(["lion"])
    assert "Tarun.Teja" in c and "CC BY" in c
