from normative_historical_165 import historical_headings


def test_historical_formula():
    p = [{'page':1,'text':'EL CONGRESO NACIONAL\nEn Nombre de la República\nNUMERO 834\nHA DADO LA SIGUIENTE LEY'}]
    assert len(historical_headings(p,'834')) == 1
    assert not historical_headings(p,'845')


def test_no_ocr_digit_guess():
    p = [{'page':1,'text':'EL CONGRESO NACIONAL\nEn Nombre de la República\nHA DADO LA SIGUIENTE LEY:\nNUMERO $45'}]
    assert not historical_headings(p,'845')


def test_incidental_reference():
    assert not historical_headings([{'page':1,'text':'Conforme a la Ley 834'}],'834')
