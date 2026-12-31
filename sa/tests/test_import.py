import contextlib
from datetime import date
from unittest import mock

from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from playwright.sync_api import Page, expect
import pytest
from requests import HTTPError, ReadTimeout
from reversion.models import Version

from core.mixins import WithEtatMixin
from core.models import Departement
from sa.import_csv import _get_departements
from sa.models import EvenementAnimal, Import
from sa.models.evenement import StatutEvenement, TypeLieu
from sa.tests.factories import EspeceFactory, EvenementAnimalFactory, FCOFactory, MaladieFactory, TypageFactory
from sa.tests.pages import ImportPage

HEADER = "Identifiant unique;Espèce;Maladie;Date de confirmation;Code INSEE commune;N° EDE;Sérotype"
ROW_1 = "TEST-SA-2026-0001;bovin;FCO;05/04/2026;67482;00210939;"
ROW_2 = "TEST-SA-2026-0002;bovin;FCO;06/04/2026;59350;00210940;"
ROW_3 = "TEST-SA-2026-0003;bovin;FCO;06/04/2026;59350;00210940;8"

COMMUNES = {
    "67482": {
        "nom": "Strasbourg",
        "centre": {"type": "Point", "coordinates": [7.7521, 48.5734]},
        "departement": {"code": "67", "nom": "Bas-Rhin"},
    },
    "59350": {
        "nom": "Lille",
        "centre": {"type": "Point", "coordinates": [3.0468, 50.6311]},
        "departement": {"code": "59", "nom": "Nord"},
    },
}


@pytest.fixture(autouse=True)
def geo_api_caches(settings):
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    _get_departements.cache_clear()
    cache.clear()
    yield
    _get_departements.cache_clear()
    cache.clear()


@pytest.fixture(autouse=True)
def departements(ensure_departements):
    return ensure_departements("Bas-Rhin", "Nord")


def _departements_by_numero():
    return {str(d.numero): d.pk for d in Departement.objects.all()}


@contextlib.contextmanager
def mock_geo_api(timeout_for=(), not_found_for=()):
    def _get(url, *args, **kwargs):
        code_insee = url.split("/communes/")[1].split("?")[0]
        if code_insee in timeout_for:
            raise ReadTimeout
        response = mock.Mock()
        if code_insee in not_found_for or code_insee not in COMMUNES:
            response.status_code = 404
            response.json.return_value = {"code": 404, "message": f"Commune {code_insee} introuvable"}
            response.raise_for_status.side_effect = HTTPError("404 Client Error", response=response)
            return response
        response.json.return_value = COMMUNES[code_insee]
        return response

    with (
        mock.patch("sa.import_csv._get_departements", _departements_by_numero),
        mock.patch("sa.import_csv.requests.get", side_effect=_get) as mocked_get,
    ):
        yield mocked_get


def _csv_file(tmp_path, *lines):
    file = tmp_path / "import.csv"
    file.write_text("\n".join((HEADER, *lines)) + "\n", encoding="utf-8")
    return file


def _post_import(client, *lines, action="create", file_name="import.csv"):
    file = SimpleUploadedFile(file_name, ("\n".join((HEADER, *lines)) + "\n").encode())
    return client.post(reverse("sa:import"), {"file": file, "action": action}).json()


def _import_result(created=0, updated=0, unchanged=0, deleted=0, failed=0):
    return {"created": created, "updated": updated, "unchanged": unchanged, "deleted": deleted, "failed": failed}


def _analysis_result(
    read, to_create=0, to_update=0, unchanged=0, to_delete=0, ignored=0, skipped_deletions=0, errors=(), preview=()
):
    return {
        "read": read,
        "to_create": to_create,
        "to_update": to_update,
        "unchanged": unchanged,
        "to_delete": to_delete,
        "ignored": ignored,
        "skipped_deletions": skipped_deletions,
        "errors": list(errors),
        "preview": list(preview),
    }


def _preview(line, id, espece, maladie, date, code_insee, ede, serotype=""):
    return {
        "line": line,
        "id": id,
        "espece": espece,
        "maladie": maladie,
        "date": date,
        "code_insee": code_insee,
        "ede": ede,
        "serotype": serotype,
    }


@pytest.fixture
def bovin_and_fco():
    return EspeceFactory(name="Bovin (Bos taurus)"), FCOFactory()


def test_import_analyses_then_creates_evenements_with_one_row_in_error(
    live_server, page: Page, tmp_path, mocked_authentification_user
):
    espece = EspeceFactory(name="Bovin (Bos taurus)")
    maladie = FCOFactory()
    file = _csv_file(
        tmp_path,
        "TEST-SA-2026-0001;bovin;FCO;05/04/2026;67482;00210939;",
        "TEST-SA-2026-0002;bovin;FCO;06/04/2026;59350;00210940;",
        f"TEST-SA-2026-0003;bovin;FCO;07/04/2026;59350;{'9' * 300};",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api() as mocked_get:
        import_page.analyse(file)
        expect(import_page.analysis_count("read")).to_have_text("3")
        expect(import_page.analysis_count("to_create")).to_have_text("2")
        expect(import_page.analysis_count("ignored")).to_have_text("1")
        expect(import_page.nothing_to_import_message).to_be_hidden()
        assert not EvenementAnimal.objects.exists()
        import_page.import_button.click()
        expect(import_page.import_result).to_be_visible()
        expect(import_page.import_count("created")).to_have_text("2")
        expect(import_page.import_count("failed")).to_have_text("0")

    assert sorted(EvenementAnimal.objects.values_list("import_id", flat=True)) == [
        "TEST-SA-2026-0001",
        "TEST-SA-2026-0002",
    ]
    assert EvenementAnimal.objects.filter(etat=WithEtatMixin.Etat.EN_COURS).count() == 2
    evenement = EvenementAnimal.objects.get(import_id="TEST-SA-2026-0001")
    assert evenement.espece == espece
    assert evenement.maladie == maladie
    assert evenement.numero_identifiant_etablissement == "00210939"
    assert evenement.date_statut_changed == date(2026, 4, 5)
    assert evenement.statut_evenement == StatutEvenement.CONFIRME
    assert evenement.createur == mocked_authentification_user.agent.structure
    assert evenement.commune == "Strasbourg"
    assert evenement.code_insee == "67482"
    assert evenement.departement.numero == "67"
    assert (round(evenement.coordinates.x, 4), round(evenement.coordinates.y, 4)) == (7.7521, 48.5734)
    assert mocked_get.call_count == 2

    contact_agent = mocked_authentification_user.agent.contact_set.get()
    contact_structure = mocked_authentification_user.agent.structure.contact_set.get()
    for evenement in EvenementAnimal.objects.all():
        assert set(evenement.contacts.all()) == {contact_agent, contact_structure}

    csv_import = Import.objects.get()
    assert csv_import.createur_structure == mocked_authentification_user.agent.structure
    assert csv_import.createur_agent == mocked_authentification_user.agent
    assert csv_import.nom_fichier == "import.csv"
    assert csv_import.results == {"created": 2, "deleted": 0, "failed": 0, "unchanged": 0, "updated": 0}
    assert [(error["stage"], error["line"]) for error in csv_import.errors] == [("validation", 3)]
    assert csv_import.maladies.get() == maladie
    assert evenement.csv_import == csv_import


def test_import_matches_espece_and_maladie_by_full_name(live_server, page: Page, tmp_path):
    espece = EspeceFactory(name="Bovin (Bos taurus)")
    maladie = FCOFactory()
    file = _csv_file(
        tmp_path,
        "TEST-SA-2026-0001;Bovin (Bos taurus);Fièvre catarrhale ovine;05/04/2026;67482;00210939;",
        "TEST-SA-2026-0002;BOVIN;fco;06/04/2026;59350;00210940;",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api():
        import_page.analyse(file)
        import_page.import_button.click()
        expect(import_page.import_result).to_be_visible()
        expect(import_page.import_count("created")).to_have_text("2")

    assert EvenementAnimal.objects.filter(espece=espece, maladie=maladie).count() == 2


def test_import_analysis_alone_creates_nothing(live_server, page: Page, tmp_path):
    EspeceFactory(name="Bovin (Bos taurus)")
    FCOFactory()
    file = _csv_file(tmp_path, "TEST-SA-2026-0001;bovin;FCO;05/04/2026;67482;00210939;")

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api():
        import_page.analyse(file)
        expect(import_page.analysis_result).to_be_visible()
        expect(import_page.error_details).to_be_hidden()

    assert not EvenementAnimal.objects.exists()
    assert not Import.objects.exists()


def test_import_ignores_row_when_geo_api_times_out(live_server, page: Page, tmp_path):
    EspeceFactory(name="Bovin (Bos taurus)")
    FCOFactory()
    file = _csv_file(
        tmp_path,
        "TEST-SA-2026-0001;bovin;FCO;05/04/2026;67482;00210939;",
        "TEST-SA-2026-0002;bovin;FCO;06/04/2026;59350;00210940;",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api(timeout_for=("59350",)):
        import_page.analyse(file)
        import_page.import_button.click()
        expect(import_page.import_result).to_be_visible()
        expect(import_page.import_count("created")).to_have_text("1")

    assert list(EvenementAnimal.objects.values_list("import_id", flat=True)) == ["TEST-SA-2026-0001"]


def test_import_ignores_row_with_insee_code_unknown_to_geo_api(live_server, page: Page, tmp_path):
    EspeceFactory(name="Bovin (Bos taurus)")
    FCOFactory()
    file = _csv_file(
        tmp_path,
        "TEST-SA-2026-0001;bovin;FCO;05/04/2026;67482;00210939;",
        "TEST-SA-2026-0002;bovin;FCO;06/04/2026;99999;00210940;",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api() as mocked_get:
        import_page.analyse(file)
        import_page.import_button.click()
        expect(import_page.import_result).to_be_visible()
        expect(import_page.import_count("created")).to_have_text("1")

    assert list(EvenementAnimal.objects.values_list("import_id", flat=True)) == ["TEST-SA-2026-0001"]
    assert sorted({call.args[0] for call in mocked_get.call_args_list}) == [
        "https://geo.api.gouv.fr/communes/67482?fields=centre,departement",
        "https://geo.api.gouv.fr/communes/99999?fields=centre,departement",
    ]


def test_import_errors_are_visible(live_server, page: Page, tmp_path):
    EspeceFactory(name="Bovin (Bos taurus)")
    FCOFactory()
    file = _csv_file(
        tmp_path,
        ";bovin;FCO;05/04/2026;67482;00210939",
        "TEST-SA-2026-0002;meuh-meuh;FCO;05/04/2026;67482;00210939",
        "TEST-SA-2026-0002;bovin;Tuberculose;06/04/2026;59350;00210940",
        "TEST-SA-2026-0002;bovin;FCO;06/04/226;59350;00210940",
        "TEST-SA-2026-0002;bovin;FCO;06/04/2026;595959;00210940",
        "TEST-SA-2026-0002;bovin;FCO;06/04/2026;59999;00210940",
        "TEST-SA-2026-0002;bovin;FCO;06/04/2026;59350;00210940;99",
        "TEST-SA-2026-0003;bovin;FCO;06/04/2026;59350;00210940",
        "test-sa-2026-0003;bovin;FCO;06/04/2026;59350;00210941",
        f"TEST-SA-2026-0004;bovin;FCO;06/04/2026;59350;{'9' * 300}",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    expected_rows = [
        [],
        ["1", "", "Identifiant unique", "", "Ce champ est obligatoire."],
        ["2", "TEST-SA-2026-0002", "Espèce", "meuh-meuh", "Espèce non reconnue"],
        [
            "3",
            "TEST-SA-2026-0002",
            "Maladie",
            "Tuberculose",
            "Maladie non reconnue ou non compatible avec l'import CSV (Seules FCO et MHE sont acceptées)",
        ],
        ["4", "TEST-SA-2026-0002", "Date de confirmation", "06/04/226", "Le date n'est pas correctement formatée"],
        ["5", "TEST-SA-2026-0002", "Code INSEE commune", "595959", "Le code insee n'est pas correctement formaté"],
        [
            "6",
            "TEST-SA-2026-0002",
            "Code INSEE commune",
            "59999",
            "Le code insee n'est pas valable ou le service de géolocalisation n'est pas joignable",
        ],
        ["7", "TEST-SA-2026-0002", "Sérotype", "99", "Sérotype non reconnu"],
        [
            "9",
            "test-sa-2026-0003",
            "Identifiant unique",
            "test-sa-2026-0003",
            "Identifiant déjà présent à la ligne 8",
        ],
        [
            "10",
            "TEST-SA-2026-0004",
            "N° EDE",
            "9" * 300,
            "Assurez-vous que cette valeur comporte au plus 255 caractères (actuellement 300).",
        ],
    ]

    with mock_geo_api(not_found_for=("59999",)):
        import_page.analyse(file)
        expect(import_page.analysis_count("ignored")).to_have_text("9")
        texts = []
        for row in page.locator("#table-0 tr").all():
            texts.append([t.strip() for t in row.locator("td").all_text_contents()])
        assert not EvenementAnimal.objects.exists()
        assert len(texts) == len(expected_rows)
        for expected in expected_rows:
            assert expected in texts, f"{expected} not found in {texts}"


def test_import_is_not_proposed_when_all_rows_are_in_error(live_server, page: Page, tmp_path):
    EspeceFactory(name="Bovin (Bos taurus)")
    FCOFactory()
    file = _csv_file(
        tmp_path,
        "TEST-SA-2026-0001;meuh-meuh;FCO;05/04/2026;67482;00210939;",
        "TEST-SA-2026-0002;bovin;Tuberculose;06/04/2026;59350;00210940;",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()
    with mock_geo_api():
        import_page.analyse(file)
        expect(import_page.analysis_count("ignored")).to_have_text("2")

    expect(import_page.nothing_to_import_message).to_be_visible()
    expect(import_page.error_details).to_be_visible()
    expect(import_page.preview).to_be_hidden()
    expect(import_page.import_button).to_be_hidden()
    page.get_by_role("button", name="Annuler").click()
    expect(page.locator("#import-modal")).to_be_hidden()


def test_import_preview_shows_at_most_five_first_valid_rows(live_server, page: Page, tmp_path):
    EspeceFactory(name="Bovin (Bos taurus)")
    maladie = FCOFactory()
    maladie.typages.all().delete()
    TypageFactory(maladie=maladie, valeur_niveau_2="8")
    file = _csv_file(
        tmp_path,
        "TEST-SA-2026-0001;bovin;FCO;05/04/2026;67482;00210939;8",
        "TEST-SA-2026-0002;meuh-meuh;FCO;06/04/2026;59350;00210940;",
        "TEST-SA-2026-0003;bovin;FCO;07/04/2026;59350;00210941;",
        "TEST-SA-2026-0004;bovin;FCO;08/04/2026;59350;00210942;",
        "TEST-SA-2026-0005;bovin;FCO;09/04/2026;59350;00210943;",
        "TEST-SA-2026-0006;bovin;FCO;10/04/2026;67482;00210944;",
        "TEST-SA-2026-0007;bovin;FCO;11/04/2026;67482;00210945;",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api():
        import_page.analyse(file)
        expect(import_page.analysis_count("to_create")).to_have_text("6")

        expect(import_page.preview).to_be_visible()
        expect(import_page.preview_toggle).to_have_text("Voir l'aperçu des 5 premières lignes valides")
        expect(import_page.preview_table).to_be_hidden()

        import_page.preview_toggle.click()
        expect(import_page.preview_table).to_be_visible()
        assert import_page.preview_headers() == [
            "Ligne",
            "Identifiant unique",
            "Espèce",
            "Maladie",
            "Date de confirmation",
            "Code INSEE commune",
            "N° EDE",
            "Sérotype",
        ]
        assert import_page.preview_rows() == [
            [
                "1",
                "TEST-SA-2026-0001",
                "Bovin (Bos taurus)",
                "Fièvre catarrhale ovine",
                "05/04/2026",
                "67482",
                "00210939",
                "8",
            ],
            [
                "3",
                "TEST-SA-2026-0003",
                "Bovin (Bos taurus)",
                "Fièvre catarrhale ovine",
                "07/04/2026",
                "59350",
                "00210941",
                "",
            ],
            [
                "4",
                "TEST-SA-2026-0004",
                "Bovin (Bos taurus)",
                "Fièvre catarrhale ovine",
                "08/04/2026",
                "59350",
                "00210942",
                "",
            ],
            [
                "5",
                "TEST-SA-2026-0005",
                "Bovin (Bos taurus)",
                "Fièvre catarrhale ovine",
                "09/04/2026",
                "59350",
                "00210943",
                "",
            ],
            [
                "6",
                "TEST-SA-2026-0006",
                "Bovin (Bos taurus)",
                "Fièvre catarrhale ovine",
                "10/04/2026",
                "67482",
                "00210944",
                "",
            ],
        ]

        import_page.import_button.click()
        expect(import_page.import_result).to_be_visible()
        expect(import_page.preview).to_be_hidden()


def test_import_with_serotype(live_server, page: Page, tmp_path, mocked_authentification_user):
    EspeceFactory(name="Bovin (Bos taurus)")
    maladie = FCOFactory()
    maladie.typages.all().delete()
    TypageFactory(maladie=maladie, valeur_niveau_2="8")
    file = _csv_file(
        tmp_path,
        # Correct for FCO
        "TEST-SA-2026-0001;bovin;FCO;05/04/2026;67482;00210939;8",
        # Incorrect for FCO
        "TEST-SA-2026-0002;bovin;FCO;06/04/2026;59350;00210940;99",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api():
        import_page.analyse(file)
        assert not EvenementAnimal.objects.exists()
        import_page.import_button.click()
        expect(import_page.import_result).to_be_visible()
        expect(import_page.import_count("created")).to_have_text("1")

    evenement = EvenementAnimal.objects.get()
    assert evenement.typage.maladie == evenement.maladie
    assert evenement.typage.valeur_niveau_2 == "8"


def test_reimport_shows_synchronisation_counts_before_and_after_confirmation(live_server, page: Page, tmp_path):
    EspeceFactory(name="Bovin (Bos taurus)")
    FCOFactory()
    import_page = ImportPage(page, live_server.url)

    with mock_geo_api():
        import_page.navigate()
        import_page.analyse(_csv_file(tmp_path, ROW_1, ROW_2))
        import_page.import_button.click()
        expect(import_page.import_count("created")).to_have_text("2")

        file = _csv_file(
            tmp_path,
            "TEST-SA-2026-0001;bovin;FCO;05/04/2026;67482;00999999",
            "TEST-SA-2026-0003;bovin;FCO;07/04/2026;59350;00210941",
            "TEST-SA-2026-0004;bovin;FCO;pas une date;59350;00210942",
        )
        import_page.navigate()
        import_page.analyse(file)
        expect(import_page.analysis_count("read")).to_have_text("3")
        expect(import_page.analysis_count("to_create")).to_have_text("1")
        expect(import_page.analysis_count("to_update")).to_have_text("1")
        expect(import_page.analysis_count("unchanged")).to_have_text("0")
        expect(import_page.analysis_count("to_delete")).to_have_text("0")
        expect(import_page.analysis_count("ignored")).to_have_text("1")
        expect(import_page.skipped_deletions_warning).to_be_visible()

        import_page.import_button.click()
        expect(import_page.import_count("created")).to_have_text("1")
        expect(import_page.import_count("updated")).to_have_text("1")
        expect(import_page.import_count("deleted")).to_have_text("0")

    assert EvenementAnimal.objects.count() == 3


def test_reimport_updates_changed_evenement_and_leaves_identical_one_untouched(client, bovin_and_fco):
    ovin = EspeceFactory(name="Ovin (Ovis aries)")
    _, fco = bovin_and_fco
    fco.typages.all().delete()
    typage = TypageFactory(maladie=fco, valeur_niveau_2="8")
    changed_row = "TEST-SA-2026-0001;ovin;FCO;08/04/2026;67482;00999999;8"
    with mock_geo_api():
        _post_import(client, ROW_1, ROW_2)
        first, second = EvenementAnimal.objects.order_by("import_id")

        assert _post_import(client, changed_row, ROW_2, action="test") == _analysis_result(
            2,
            to_update=1,
            unchanged=1,
            preview=[
                _preview(
                    1,
                    "TEST-SA-2026-0001",
                    "Ovin (Ovis aries)",
                    "Fièvre catarrhale ovine",
                    "08/04/2026",
                    "67482",
                    "00999999",
                    "8",
                ),
                _preview(
                    2,
                    "TEST-SA-2026-0002",
                    "Bovin (Bos taurus)",
                    "Fièvre catarrhale ovine",
                    "06/04/2026",
                    "59350",
                    "00210940",
                ),
            ],
        )
        assert _post_import(client, changed_row, ROW_2) == _import_result(updated=1, unchanged=1)

    assert EvenementAnimal.objects.count() == 2
    updated = EvenementAnimal.objects.get(pk=first.pk)
    assert updated.numero == first.numero
    assert updated.espece == ovin
    assert updated.typage == typage
    assert updated.date_statut_changed == date(2026, 4, 8)
    assert updated.numero_identifiant_etablissement == "00999999"
    assert Version.objects.get_for_object(updated).count() == 2
    assert Version.objects.get_for_object(second).count() == 1


def test_reimport_overwrites_manual_changes_on_imported_fields_only(client, bovin_and_fco):
    _, fco = bovin_and_fco
    with mock_geo_api() as mocked_get:
        _post_import(client, ROW_1)
        evenement = EvenementAnimal.objects.get()
        evenement.numero_identifiant_etablissement = "MODIFIE"
        evenement.typage = TypageFactory(maladie=fco)
        evenement.commentaire = "Commentaire saisi dans Sèves"
        evenement.coordinates = Point(7.7, 48.5, srid=4326)
        evenement.save()
        cache.clear()
        mocked_get.reset_mock()

        assert _post_import(client, ROW_1) == _import_result(updated=1)

    evenement.refresh_from_db()
    assert evenement.numero_identifiant_etablissement == "00210939"
    assert evenement.typage is None
    assert evenement.commentaire == "Commentaire saisi dans Sèves"
    assert (evenement.coordinates.x, evenement.coordinates.y) == (7.7, 48.5)
    mocked_get.assert_not_called()


def test_reimport_with_new_insee_code_recomputes_location(client, bovin_and_fco):
    with mock_geo_api():
        _post_import(client, ROW_1)
        evenement = EvenementAnimal.objects.get()
        assert _post_import(client, "TEST-SA-2026-0001;bovin;FCO;05/04/2026;59350;00210939") == _import_result(
            updated=1
        )

    evenement.refresh_from_db()
    assert evenement.code_insee == "59350"
    assert evenement.commune == "Lille"
    assert evenement.departement.numero == "59"
    assert (round(evenement.coordinates.x, 4), round(evenement.coordinates.y, 4)) == (3.0468, 50.6311)
    assert evenement.type_lieu == TypeLieu.FARM


def test_reimport_soft_deletes_absent_evenement_and_creates_a_new_one_if_it_reappears(client, bovin_and_fco):
    with mock_geo_api():
        _post_import(client, ROW_1, ROW_2)
        absent = EvenementAnimal.objects.get(import_id="TEST-SA-2026-0002")
        assert _post_import(client, ROW_1) == _import_result(unchanged=1, deleted=1)

        deleted = EvenementAnimal._base_manager.get(pk=absent.pk)
        assert deleted.is_deleted
        assert deleted.numero == absent.numero
        assert client.get(absent.get_absolute_url()).status_code == 404

        assert _post_import(client, ROW_1, ROW_2) == _import_result(created=1, unchanged=1)

    recreated = EvenementAnimal.objects.get(import_id="TEST-SA-2026-0002")
    assert recreated.numero != absent.numero
    assert EvenementAnimal._base_manager.get(pk=absent.pk).is_deleted


def test_reimport_rejects_maladie_change_on_existing_evenement(client, bovin_and_fco):
    MaladieFactory(name="Maladie hémorragique épizootique", acronym="MHE")
    with mock_geo_api():
        _post_import(client, ROW_1, ROW_2)
        summary = _post_import(client, "TEST-SA-2026-0001;bovin;MHE;05/04/2026;67482;00210939", ROW_2, action="test")

    assert summary == _analysis_result(
        2,
        unchanged=1,
        ignored=1,
        skipped_deletions=1,
        preview=[
            _preview(
                2,
                "TEST-SA-2026-0002",
                "Bovin (Bos taurus)",
                "Fièvre catarrhale ovine",
                "06/04/2026",
                "59350",
                "00210940",
            )
        ],
        errors=[
            {
                "line": 1,
                "id": "TEST-SA-2026-0001",
                "field": "Maladie",
                "value": "MHE",
                "message": "La maladie d'un événement déjà importé ne peut pas être modifiée",
            }
        ],
    )


def test_reimport_leaves_evenements_from_other_files_and_manual_ones_untouched(
    client, bovin_and_fco, mocked_authentification_user
):
    with mock_geo_api():
        _post_import(client, ROW_1, file_name="suivi.csv")
        manual = EvenementAnimalFactory(
            createur=mocked_authentification_user.agent.structure, import_id="TEST-SA-2026-0002"
        )

        assert _post_import(client, ROW_1, ROW_2, file_name="suivi-v2.csv") == _import_result(created=2)

    assert EvenementAnimal.objects.count() == 4
    assert (
        EvenementAnimal.objects.get(pk=manual.pk).numero_identifiant_etablissement
        == manual.numero_identifiant_etablissement
    )


def test_file_without_rows_is_rejected(client):
    file = SimpleUploadedFile("import.csv", f"{HEADER}\n".encode())
    response = client.post(reverse("sa:import"), {"file": file, "action": "create"})

    assert response.status_code == 400
    assert response.json() == {"error": "Le fichier ne contient aucune ligne à importer."}
    assert not Import.objects.exists()


def test_import_performances(client, bovin_and_fco, django_assert_max_num_queries):
    _, fco = bovin_and_fco
    fco.typages.all().delete()
    TypageFactory(maladie=fco, valeur_niveau_2="8")
    with mock_geo_api():
        with django_assert_max_num_queries(49):
            _post_import(client, ROW_1, ROW_2, ROW_3)


def test_import_works_with_comma_delimiter(live_server, page: Page, tmp_path):
    espece = EspeceFactory(name="Bovin (Bos taurus)")
    maladie = FCOFactory()
    file = tmp_path / "import.csv"
    line = "TEST-SA-2026-0001,Bovin (Bos taurus),Fièvre catarrhale ovine,05/04/2026,67482,00210939,"
    file.write_text("\n".join((HEADER.replace(";", ","), line)) + "\n", encoding="utf-8")
    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api():
        import_page.analyse(file)
        import_page.import_button.click()
        expect(import_page.import_result).to_be_visible()
        expect(import_page.import_count("created")).to_have_text("1")

    assert EvenementAnimal.objects.filter(espece=espece, maladie=maladie).count() == 1


def test_import_list_page_content(
    live_server,
    page: Page,
    mocked_authentification_user,
):
    fco = FCOFactory()
    for i in range(3):
        import_sa = Import.objects.create(
            createur_agent=mocked_authentification_user.agent,
            createur_structure=mocked_authentification_user.agent.structure,
            results={"created": 10, "failed": 1, "deleted": 2, "updated": 3, "unchanged": 4},
        )
    import_sa.maladies.add(fco)
    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    expect(import_page.last_import_table_cell(1)).to_have_text("FCO")
    expect(import_page.last_import_table_cell(2)).to_have_text("Doe JohnStructure Test")
    expect(import_page.last_import_table_cell(3)).to_have_text(
        """10 ajoutés 3 mis à jour 2 supprimés 4 ignorés 1 en erreur"""
    )

    expect(import_page.page.get_by_text("Voir l'historique des imports (2)", exact=True)).to_be_visible()


def test_import_with_serotype_and_unknown_maladie(live_server, page: Page, tmp_path, mocked_authentification_user):
    EspeceFactory(name="Bovin (Bos taurus)")
    maladie = FCOFactory()
    maladie.typages.all().delete()
    TypageFactory(maladie=maladie, valeur_niveau_2="8")
    file = _csv_file(
        tmp_path,
        "TEST-SA-2026-0001;bovin;Ma maladie inconnue;05/04/2026;67482;00210939;8",
    )

    import_page = ImportPage(page, live_server.url)
    import_page.navigate()

    with mock_geo_api():
        import_page.analyse(file)
        expect(import_page.analysis_count("ignored")).to_have_text("1")
        import_page.page.get_by_text("Voir le détail des erreurs").click()
        expect(
            import_page.page.get_by_text(
                "Maladie non reconnue ou non compatible avec l'import CSV (Seules FCO et MHE sont acceptées)",
                exact=True,
            )
        ).to_be_visible()
