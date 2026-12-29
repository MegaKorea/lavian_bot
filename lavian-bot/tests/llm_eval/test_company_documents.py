"""Paid document suite. The shared test database is dropped after the run."""

import pytest
from alembic import command

from lavian.llm.embeddings import LiteLLMEmbeddingGateway
from tests.db.conftest import _alembic_config, _temporary_database
from tests.llm_eval.document_run import ingest_samples, run_once, run_question
from tests.llm_eval.document_scoring import passes, report
from tests.llm_eval.results_table import SummaryTable


@pytest.fixture
def migrated_database(eval_config):
    """Keep the corpus out of other suites even when all evals share a pytest process."""
    if not eval_config.embedding_model:
        pytest.skip("requires EMBEDDING_MODEL")
    with _temporary_database() as database:
        command.upgrade(_alembic_config(database), "head")
        yield database


@pytest.mark.llm_eval
async def test_company_documents(eval_settings, open_user, llm_gateway, review, pytestconfig):
    async with open_user() as owner:
        warehouse = await ingest_samples(owner, LiteLLMEmbeddingGateway(eval_settings))

    async def attempt(case):
        async with open_user() as user:
            return await run_question(case, user, llm_gateway, review, warehouse)

    results = await run_once(attempt)
    pytestconfig.pluginmanager.register(SummaryTable("REQ-002", lambda: report(results)))
    if not passes(results):
        pytest.fail("Document acceptance thresholds not met", pytrace=False)
