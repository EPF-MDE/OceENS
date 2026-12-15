from sqlmodel import Session, SQLModel, create_engine

from oceens.models import Program
from oceens.services.export_csv import generate_csv_response
from oceens.sondage_loader import load_sondage_complet
from tests.results_survey import RECORDED, SURVEY_ID, results_rows


def test_the_export_reads_the_session_it_is_given():
    elsewhere = create_engine("sqlite://")
    SQLModel.metadata.create_all(elsewhere)
    with Session(elsewhere) as session:
        session.add(Program(code="MECA", name="Mécanique", campus="Montpellier"))
        session.add_all(results_rows())
        session.commit()
        exported = generate_csv_response(load_sondage_complet(session, SURVEY_ID)).body
    assert exported == (RECORDED / "export.csv").read_bytes()
