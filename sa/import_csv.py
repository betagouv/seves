import csv
from dataclasses import dataclass, field
from datetime import datetime
import functools
from functools import partial
import io
import logging
import re

from django.conf import settings
from django.contrib.gis.geos import Point
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
import requests
from requests import ReadTimeout

from core.mixins import WithEtatMixin, normalize
from core.models import Contact, Departement
from sa.models import Analyse, Espece, EspeceConcernee, EvenementAnimal, Maladie, Veterinaire
from sa.models.evenement import StatutAnimal, StatutEvenement, TypeLieu

IMPORTABLE_MALADIE_ACRONYMS = ("FCO", "MHE")
ID_COLUMN = "Identifiant unique"
ESPECE_COLUMN = "Espèce"
MALADIE_COLUMN = "Maladie"
DATE_COLUMN = "Date de confirmation"
INSEE_COLUMN = "Code INSEE commune"
EDE_COLUMN = "N° EDE"
SEROTYPE_COLUMN = "Sérotype"
MANDATORY_COLUMNS = (
    ID_COLUMN,
    ESPECE_COLUMN,
    MALADIE_COLUMN,
    DATE_COLUMN,
    INSEE_COLUMN,
    EDE_COLUMN,
)
COLUMNS = (*MANDATORY_COLUMNS, SEROTYPE_COLUMN)
COLUMN_BY_MODEL_FIELD = {"import_id": ID_COLUMN, "numero_identifiant_etablissement": EDE_COLUMN}
CODE_INSEE_RE = re.compile(settings.RE_INSEE_CODE)
UPDATABLE_FIELDS = ("espece_id", "typage_id", "numero_identifiant_etablissement", "date_statut_changed")
LOCATION_FIELDS = ("commune", "code_insee", "departement_id", "coordinates")
GEO_DATA_CACHE_TIMEOUT = 30 * 24 * 60 * 60
PREVIEWED_ROWS = 5

logger = logging.getLogger(__name__)


@dataclass
class CSVImportError:
    line: int
    id: str
    field: str
    value: str
    message: str


class MissingColumnsError(Exception):
    pass


class EmptyFileError(Exception):
    pass


class UnableToLocateException(Exception):
    pass


def _clean(value):
    return " ".join(normalize(value).split())


def _especes_by_name():
    especes = {}
    for espece in Espece.objects.all():
        especes.setdefault(_clean(espece.name.rsplit("(", 1)[0]), espece)
        especes[_clean(espece.name)] = espece
    return especes


def _maladies_by_name():
    maladies = {}
    for maladie in Maladie.objects.filter(acronym__in=IMPORTABLE_MALADIE_ACRONYMS):
        maladies[_clean(maladie.name)] = maladie
        maladies[_clean(maladie.acronym)] = maladie
    return maladies


@functools.cache
def _get_departements():
    return {str(d.numero): d.pk for d in Departement.objects.all()}


def _fetch_geo_data_from_insee_code(insee_code):
    try:
        response = requests.get(f"{settings.GEO_API_ROOT}/communes/{insee_code}?fields=centre,departement", timeout=8)
    except ReadTimeout:
        raise UnableToLocateException

    try:
        response.raise_for_status()
        response = response.json()
    except Exception:
        # Insee code is not valid, json is not valid, any other error
        raise UnableToLocateException

    departements = _get_departements()

    try:
        data = {
            "commune": response["nom"],
            "code_insee": insee_code,
            "departement_id": departements[response["departement"]["code"]],
            "coordinates": Point(response["centre"]["coordinates"][0], response["centre"]["coordinates"][1], srid=4326),
        }
    except KeyError:
        raise UnableToLocateException

    return data


def _get_geo_data_from_insee_code(insee_code):
    return cache.get_or_set(
        f"sa_import_geo_data_{insee_code}",
        lambda: _fetch_geo_data_from_insee_code(insee_code),
        GEO_DATA_CACHE_TIMEOUT,
    )


def _get_typages():
    typages = {}
    for maladie in Maladie.objects.filter(acronym__in=IMPORTABLE_MALADIE_ACRONYMS).prefetch_related("typages"):
        typages[maladie.pk] = {t.valeur_niveau_2: t.id for t in maladie.typages.all()}
    return typages


def _parse_row(row, especes, maladies, user, line_number, typages, previous):
    errors = []

    if not all(row[column] for column in MANDATORY_COLUMNS):
        for column in MANDATORY_COLUMNS:
            if not row[column]:
                errors.append(
                    CSVImportError(
                        line=line_number,
                        id=row.get(ID_COLUMN),
                        field=column,
                        value="",
                        message="Ce champ est obligatoire.",
                    )
                )

    code_insee = row[INSEE_COLUMN].upper()
    geo_data = {}
    if CODE_INSEE_RE.match(code_insee):
        # The existing location, possibly corrected by hand, is kept as long as the commune does not change
        if previous and previous.code_insee == code_insee:
            geo_data = {"code_insee": code_insee}
        else:
            try:
                geo_data = _get_geo_data_from_insee_code(code_insee)
            except UnableToLocateException:
                errors.append(
                    CSVImportError(
                        line=line_number,
                        id=row.get(ID_COLUMN),
                        field=INSEE_COLUMN,
                        value=code_insee,
                        message="Le code insee n'est pas valable ou le service de géolocalisation n'est pas joignable",
                    )
                )
    else:
        errors.append(
            CSVImportError(
                line=line_number,
                id=row.get(ID_COLUMN),
                field=INSEE_COLUMN,
                value=code_insee,
                message="Le code insee n'est pas correctement formaté",
            )
        )

    if row[DATE_COLUMN]:
        try:
            date_confirmation = datetime.strptime(row[DATE_COLUMN], "%d/%m/%Y").date()
        except ValueError:
            errors.append(
                CSVImportError(
                    line=line_number,
                    id=row.get(ID_COLUMN),
                    field=DATE_COLUMN,
                    value=row[DATE_COLUMN],
                    message="Le date n'est pas correctement formatée",
                )
            )

    espece = especes.get(_clean(row[ESPECE_COLUMN]))
    if row[ESPECE_COLUMN] and not espece:
        errors.append(
            CSVImportError(
                line=line_number,
                id=row.get(ID_COLUMN),
                field=ESPECE_COLUMN,
                value=row[ESPECE_COLUMN],
                message="Espèce non reconnue",
            )
        )

    maladie = maladies.get(_clean(row[MALADIE_COLUMN]))
    if row[MALADIE_COLUMN] and not maladie:
        errors.append(
            CSVImportError(
                line=line_number,
                id=row.get(ID_COLUMN),
                field=MALADIE_COLUMN,
                value=row[MALADIE_COLUMN],
                message="Maladie non reconnue ou non compatible avec l'import CSV (Seules FCO et MHE sont acceptées)",
            )
        )
    # As the event number depends on the maladie, it cannot change once the event exists
    elif maladie and previous and previous.maladie_id != maladie.pk:
        errors.append(
            CSVImportError(
                line=line_number,
                id=row.get(ID_COLUMN),
                field=MALADIE_COLUMN,
                value=row[MALADIE_COLUMN],
                message="La maladie d'un événement déjà importé ne peut pas être modifiée",
            )
        )

    serotype = _clean(row.get(SEROTYPE_COLUMN, ""))
    typage = None
    if serotype and maladie:
        try:
            typage = typages[maladie.pk][serotype]
        except KeyError:
            errors.append(
                CSVImportError(
                    line=line_number,
                    id=row.get(ID_COLUMN),
                    field=SEROTYPE_COLUMN,
                    value=row[SEROTYPE_COLUMN],
                    message="Sérotype non reconnu",
                )
            )

    if len(errors):
        return None, [e.__dict__ for e in errors]

    fields = {
        "etat": WithEtatMixin.Etat.EN_COURS,
        "import_id": row[ID_COLUMN],
        "espece": espece,
        "maladie": maladie,
        "typage_id": typage,
        "statut_animal": StatutAnimal.DETENU,
        "numero_identifiant_etablissement": row[EDE_COLUMN],
        "date_statut_changed": date_confirmation,
        "statut_evenement": StatutEvenement.CONFIRME,
        "createur_id": user.agent.structure.id,
        "type_lieu": TypeLieu.FARM,
        **geo_data,
    }
    evenement = EvenementAnimal(**fields)
    try:
        evenement.full_clean(
            exclude=[f.name for f in EvenementAnimal._meta.fields if f.name not in fields],
        )
    except ValidationError as error:
        for name, messages in error.message_dict.items():
            column = COLUMN_BY_MODEL_FIELD.get(name, "")
            errors.append(
                CSVImportError(
                    line=line_number,
                    id=row.get(ID_COLUMN),
                    field=column,
                    value=row.get(column, ""),
                    message=" ".join(messages),
                )
            )
        return None, [e.__dict__ for e in errors]
    return evenement, []


def _preview_row(line, evenement, row):
    return {
        "line": line,
        "id": evenement.import_id,
        "espece": evenement.espece.name,
        "maladie": evenement.maladie.name,
        "date": evenement.date_statut_changed.strftime("%d/%m/%Y"),
        "code_insee": evenement.code_insee,
        "ede": evenement.numero_identifiant_etablissement,
        "serotype": row[SEROTYPE_COLUMN],
    }


def _apply_changes(evenement, parsed):
    fields = UPDATABLE_FIELDS
    if parsed.code_insee != evenement.code_insee:
        fields = (*UPDATABLE_FIELDS, *LOCATION_FIELDS)
    changed_fields = [f for f in fields if getattr(evenement, f) != getattr(parsed, f)]
    for f in changed_fields:
        setattr(evenement, f, getattr(parsed, f))
    return changed_fields


def _create(evenement):
    evenement._prefetched_objects_cache = {
        "contacts": Contact.objects.none(),
        "analyses": Analyse.objects.none(),
        "veterinaires": Veterinaire.objects.none(),
        "especes_exposees": EspeceConcernee.objects.none(),
    }
    evenement.save()
    return evenement


def _run(operation, evenement, errors, action, line=None):
    try:
        with transaction.atomic():
            result = operation()
    except Exception as e:
        logger.warning(f"Could not {action} imported row {evenement.import_id} (line {line}): {e}")
        errors.append(
            {
                "stage": "execution",
                "line": line,
                "id": evenement.import_id,
                "operation": action,
                "type": type(e).__name__,
                "message": str(e),
            }
        )
        return False, None
    return True, result


def add_user_contacts_bulk(evenements, user):
    agent_contact = Contact.objects.get(agent=user.agent)
    contacts = [agent_contact, agent_contact.get_structure_contact()]

    through = EvenementAnimal.contacts.through
    through.objects.bulk_create(
        [
            through(evenementanimal_id=evenement.pk, contact_id=contact.pk)
            for evenement in evenements
            for contact in contacts
            if contact
        ],
        ignore_conflicts=True,
    )


@dataclass
class ImportPlan:
    read: int = 0
    invalid: int = 0
    duplicates: int = 0
    unchanged: int = 0
    skipped_deletions: int = 0
    to_create: list = field(default_factory=list)
    to_update: list = field(default_factory=list)
    to_delete: list = field(default_factory=list)
    errors: list = field(default_factory=list)
    maladies: set = field(default_factory=set)
    preview: list = field(default_factory=list)

    def summary(self):
        return {
            "read": self.read,
            "to_create": len(self.to_create),
            "to_update": len(self.to_update),
            "unchanged": self.unchanged,
            "to_delete": len(self.to_delete),
            "ignored": self.invalid + self.duplicates,
            "skipped_deletions": self.skipped_deletions,
            "errors": self.errors,
            "preview": self.preview,
        }

    def apply(self, csv_import, user):
        result = {"created": 0, "updated": 0, "unchanged": self.unchanged, "deleted": 0, "failed": 0}
        errors = [{"stage": "validation", **error} for error in self.errors]
        objects = []
        for line, evenement in self.to_create:
            evenement.csv_import = csv_import
            done, obj = _run(partial(_create, evenement), evenement, errors, "create", line)
            result["created" if done else "failed"] += 1
            if done:
                objects.append(obj)
        for line, evenement, changed_fields in self.to_update:
            done, _obj = _run(partial(evenement.save, update_fields=changed_fields), evenement, errors, "update", line)
            result["updated" if done else "failed"] += 1
        for evenement in self.to_delete:
            done, _obj = _run(partial(evenement.soft_delete, user), evenement, errors, "delete")
            result["deleted" if done else "failed"] += 1

        add_user_contacts_bulk(objects, user)
        return result, errors


def _get_previously_imported_evenements(structure, file_name):
    evenements = EvenementAnimal.objects.filter(
        csv_import__createur_structure=structure, csv_import__nom_fichier=file_name
    )
    return {evenement.import_id.lower(): evenement for evenement in evenements}


def parse_csv(file, user):
    content = file.read().decode(encoding="utf-8-sig")

    try:
        dialect = csv.Sniffer().sniff(content[:4096], delimiters=";,\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ";"

    reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)

    if not reader.fieldnames:
        raise EmptyFileError
    if missing := [column for column in MANDATORY_COLUMNS if column not in reader.fieldnames]:
        raise MissingColumnsError(", ".join(missing))

    previously_imported = _get_previously_imported_evenements(user.agent.structure, file.name)
    especes = _especes_by_name()
    maladies = _maladies_by_name()
    typages = _get_typages()
    plan, first_lines = ImportPlan(), {}

    for raw_row in reader:
        plan.read += 1
        cleaned_row = {column: (raw_row.get(column) or "").strip() for column in COLUMNS}
        identifiant = cleaned_row[ID_COLUMN].lower()
        if identifiant in first_lines:
            plan.duplicates += 1
            plan.errors.append(
                CSVImportError(
                    line=plan.read,
                    id=cleaned_row[ID_COLUMN],
                    field=ID_COLUMN,
                    value=cleaned_row[ID_COLUMN],
                    message=f"Identifiant déjà présent à la ligne {first_lines[identifiant]}",
                ).__dict__
            )
            continue

        previous = previously_imported.get(identifiant)
        evenement, errors = _parse_row(cleaned_row, especes, maladies, user, plan.read, typages, previous)
        plan.errors.extend(errors)
        if not evenement:
            plan.invalid += 1
            continue
        first_lines[identifiant] = plan.read
        if len(plan.preview) < PREVIEWED_ROWS:
            plan.preview.append(_preview_row(plan.read, evenement, cleaned_row))

        if not previous:
            plan.maladies.add(evenement.maladie)
            plan.to_create.append((plan.read, evenement))
        elif changed_fields := _apply_changes(previous, evenement):
            plan.maladies.add(evenement.maladie)
            plan.to_update.append((plan.read, previous, changed_fields))
        else:
            plan.unchanged += 1

    if not plan.read:
        raise EmptyFileError

    absent = [evenement for identifiant, evenement in previously_imported.items() if identifiant not in first_lines]
    # An invalid row may belong to an evenement that is still followed, so nothing is deleted in that case
    if plan.invalid:
        plan.skipped_deletions = len(absent)
    else:
        plan.to_delete = absent
    return plan
