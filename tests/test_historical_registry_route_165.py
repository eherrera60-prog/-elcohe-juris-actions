from unittest.mock import MagicMock, patch
from tests.test_historical_derivative_fallback_165 import fixture
import normative_registry_165 as reg


def test_historical_registry_uses_specialized_route_for_missing_and_ordinary_candidates():
    pdf, pages, sha, url, provenance = fixture()
    for status in ('ARTICLE_NOT_LOCATED', 'ARTICLE_CANDIDATE', 'ARTICLE_AMBIGUOUS'):
        conn = MagicMock(); cur = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
        cur.fetchone.side_effect = [(1, 1, sha, 'Ley 834', url, 'HISTORICAL_SEGMENT_UNVERIFIED', 1), (pdf, provenance)]
        cur.fetchall.return_value = [(1, pages[0]['text'], 'OCR_SPA')]
        with patch.object(reg, 'connect_db', return_value=conn), patch.object(reg, 'init_schema'), patch.object(reg, 'read_validation_context', return_value=[]), patch.object(reg, 'read_legal_decision_context', return_value=[]), patch('normative_engine_165.locate_instrument_article', return_value={'status':status,'candidates':[]}):
            result = reg.retrieve_normative_evidence('Artículo 45 de la Ley 834', {'role':'admin','sub':'test'})
        assert result['status']=='HISTORICAL_ARTICLE_CANDIDATES_PENDING_REVIEW'
        assert len(result['items'])==1
        assert result['items'][0]['historical_reference_start']['original_page']==10
        assert not result['article_verified'] and result['review_required']
