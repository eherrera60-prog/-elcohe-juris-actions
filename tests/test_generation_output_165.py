import legal_generation_165 as g

def test_long_draft_and_pilot_limits():
    output = {'text': 'a' * 7000, 'evidence_ids': []}
    assert g.validate_output(output, [], draft=True) is None
    assert g.validate_output(output, []) == 'OUTPUT_TEXT_TOO_LONG'
    assert g.validate_output({'text':'a'*12001,'evidence_ids':[]}, [], draft=True) == 'OUTPUT_TEXT_TOO_LONG'

def test_output_diagnostics():
    for output, reason in [(None,'OUTPUT_NOT_OBJECT'), ({},'OUTPUT_FIELDS_MISSING'), ({'text':' ','evidence_ids':[]},'OUTPUT_TEXT_INVALID'), ({'text':'ok','evidence_ids':'x'},'OUTPUT_IDS_INVALID'), ({'text':'ok','evidence_ids':['x']},'OUTPUT_ID_UNAUTHORIZED')]:
        assert g.validate_output(output, [], draft=True) == reason
    assert g.validate_output({'text':'ok','evidence_ids':['x']}, [{'id':'x'}], draft=True) is None
