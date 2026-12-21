"""Aufbereitung der Seiten: Klassen, die als eigene weiterleben."""


def test_galerie_bleibt_als_raster_erkennbar():
    """HELF-537: Die Galerie der Quelle (ul.gallery, div.gallerytext) behält eigene Klassen, sonst wäre sie eine
    Aufzählung mit Punkten."""
    from lxml import html as lhtml

    from app.bausteine import html as h

    wurzel = lhtml.fragment_fromstring('<ul class="center gallery mw-gallery-traditional"><li class="gallerybox">'
                                       '<div class="thumb"><span><img src="a.png" alt="A"></span></div>'
                                       '<div class="gallerytext"><a class="wl" href="x">A</a></div></li></ul>', create_parent="div")
    h.saeubern(wurzel)
    assert h.als_html(wurzel[0]) == ('<ul class="galerie"><li><div><span><img src="a.png" alt="A"></span></div>'
                                     '<div class="galerie-text"><a class="wl" href="x">A</a></div></li></ul>')
