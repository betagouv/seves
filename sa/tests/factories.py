from datetime import timedelta
import random

from django.contrib.gis.geos import Point
from django_countries import Countries
import factory
from factory.django import DjangoModelFactory
from factory.fuzzy import FuzzyChoice
from faker import Faker

from core.factories import DepartementFactory
from core.models import Structure
from sa.models import (
    Analyse,
    Espece,
    EspeceConcernee,
    EvenementAnimal,
    Laboratoire,
    Maladie,
    MethodeAnalyse,
    SituationUniteRegle,
    Typage,
    Veterinaire,
)
from sa.models.analyse import ResultatAnalyse
from sa.models.evenement import (
    ContexteSuspicion,
    Foyer,
    HumanInvolved,
    MesureDeControle,
    OrigineInfection,
    StatutAnimal,
    StatutEvenement,
    TypeLieu,
)
from sa.models.laboratoire import LaboratoireType
from sa.models.maladie import LIGHT_DISPLAY_MALADIE_ACRONYMS, DescriptionType
from sa.models.veterinaire import TypeVeterinaire

fake = Faker("fr_FR")


MALADIES = [
    ("Salmonellose (Salmonella)", "SAL", DescriptionType.SALMONELLE, True, False, True, "Sérotype", None, "Émergent"),
    ("Rage", "RAG", DescriptionType.NOTIFY_ASAP, True, False, True, "Sous-type", None, "Émergent"),
    ("Brucellose", "BRU", DescriptionType.NOTIFY_ASAP, True, False, True, "Espèce", None, "Autre spoligotype"),
    (
        "Tuberculose",
        "TUB",
        DescriptionType.TUBERCULOSE,
        True,
        False,
        True,
        "Espèce",
        "Spoligotype",
        "Autre spoligotype",
    ),
    (
        "Fièvre catarrhale ovine",
        "FCO",
        DescriptionType.NOTIFY_CONFIRMED,
        False,
        False,
        True,
        "Sérotype",
        None,
        "Émergent",
    ),
    (
        "Acarapiose des abeilles (Acarapis woodi)",
        "DIV",
        DescriptionType.NOTIFY_CONFIRMED,
        False,
        False,
        True,
        None,
        None,
        "Typage complémentaire",
    ),
    (
        "Adénomatose pulmonaire ovine",
        "DIV",
        DescriptionType.NOTIFY_CONFIRMED,
        False,
        False,
        True,
        None,
        None,
        "Typage complémentaire",
    ),
    (
        "Dermatose nodulaire contagieuse",
        "DNC",
        DescriptionType.CARTOGIP,
        True,
        True,
        False,
        None,
        None,
        "Typage complémentaire",
    ),
]

MALADIES_WITHOUT_LIGHT_DISPLAY = [maladie for maladie in MALADIES if maladie[1] not in LIGHT_DISPLAY_MALADIE_ACRONYMS]


class MaladieFactory(DjangoModelFactory):
    class Meta:
        model = Maladie
        django_get_or_create = ("name",)
        skip_postgeneration_save = True

    class Params:
        maladie_ref = factory.Iterator(MALADIES_WITHOUT_LIGHT_DISPLAY)

    name = factory.LazyAttribute(lambda o: o.maladie_ref[0])
    acronym = factory.LazyAttribute(lambda o: o.maladie_ref[1])
    description_type = factory.LazyAttribute(lambda o: o.maladie_ref[2])
    needs_arrete = factory.LazyAttribute(lambda o: o.maladie_ref[3])
    needs_dates_desinfection = factory.LazyAttribute(lambda o: o.maladie_ref[4])
    needs_date_nd = factory.LazyAttribute(lambda o: o.maladie_ref[5])
    intitule_typage_niveau_2 = factory.LazyAttribute(lambda o: o.maladie_ref[6] or "")
    intitule_typage_niveau_3 = factory.LazyAttribute(lambda o: o.maladie_ref[7] or "")
    intitule_typage_champ_libre = factory.LazyAttribute(lambda o: o.maladie_ref[8])

    @factory.post_generation
    def especes_concernees(self, create, extracted, **kwargs):
        if not create:
            return
        if extracted:
            self.especes_concernees.set(extracted)


class RageFactory(MaladieFactory):
    class Params:
        maladie_ref = MALADIES[1]


class BrucelloseFactory(MaladieFactory):
    class Params:
        maladie_ref = MALADIES[2]


class TuberculoseFactory(MaladieFactory):
    class Params:
        maladie_ref = MALADIES[3]


class FCOFactory(MaladieFactory):
    class Params:
        maladie_ref = MALADIES[4]


class AcarapioseFactory(MaladieFactory):
    class Params:
        maladie_ref = MALADIES[5]


class AdenomatoseFactory(MaladieFactory):
    class Params:
        maladie_ref = MALADIES[6]


class DNCFactory(MaladieFactory):
    class Params:
        maladie_ref = MALADIES[7]


class EspeceFactory(DjangoModelFactory):
    class Meta:
        model = Espece
        django_get_or_create = ("name",)

    name = factory.Faker("sentence", nb_words=3)
    is_highlighted = False


class TypageFactory(DjangoModelFactory):
    class Meta:
        model = Typage
        django_get_or_create = (
            "maladie",
            "valeur_niveau_2",
            "valeur_niveau_3",
        )

    maladie = factory.SubFactory(MaladieFactory)
    valeur_niveau_2 = ""
    valeur_niveau_3 = ""


class SituationUniteRegleFactory(DjangoModelFactory):
    class Meta:
        model = SituationUniteRegle
        django_get_or_create = ("espece", "type_lieu", "mode_elevage", "type_production", "type_elevage")

    espece = factory.SubFactory(EspeceFactory)
    type_lieu = "Élevage"
    mode_elevage = ""
    type_production = ""
    type_elevage = ""


class LaboratoireFactory(DjangoModelFactory):
    class Meta:
        model = Laboratoire
        django_get_or_create = ("name",)

    name = factory.Sequence(lambda n: f"Laboratoire {n}")
    external_id = factory.Sequence(lambda n: f"LAB-{n:06d}")
    code = factory.Sequence(lambda n: f"CODE-{n}")
    laboratoire_type = FuzzyChoice(LaboratoireType.values)


class MethodeAnalyseFactory(DjangoModelFactory):
    class Meta:
        model = MethodeAnalyse
        django_get_or_create = ("libelle",)
        skip_postgeneration_save = True

    libelle = factory.Sequence(lambda n: f"Méthode {n}")

    @factory.post_generation
    def laboratoires(self, create, extracted, **kwargs):
        if not create:
            return
        if extracted:
            self.laboratoires.set(extracted)


class EvenementAnimalFactory(DjangoModelFactory):
    date_creation = factory.Faker("date_this_decade")
    maladie = factory.SubFactory("sa.tests.factories.MaladieFactory")
    statut_animal = FuzzyChoice([choice[0] for choice in StatutAnimal.choices])
    statut_evenement = FuzzyChoice([choice[0] for choice in StatutEvenement.choices])
    numero_annee = factory.Faker("year")

    numero_identifiant_etablissement = factory.Sequence(lambda n: f"ID-{n:06d}")
    raison_sociale_etablissement = factory.Faker("company", locale="fr_FR")
    departement_etablissement = factory.SubFactory("core.factories.DepartementFactory")
    autre_identifiant_etablissement = factory.Sequence(lambda n: f"TEST-{n:06d}")
    adresse_lieu_dit_etablissement = factory.Faker("street_address", locale="fr_FR")
    code_insee_etablissement = factory.LazyFunction(lambda: fake.numerify("#####"))
    siret_etablissement = factory.LazyFunction(lambda: fake.numerify("##############"))
    commune_etablissement = factory.Faker("city", locale="fr_FR")
    pays_etablissement = FuzzyChoice([c.code for c in Countries()])

    adresse_lieu_dit = factory.Faker("street_address")
    commune = factory.Faker("city")
    code_insee = factory.Faker("numerify", text="#####")
    departement = factory.SubFactory("core.factories.DepartementFactory")
    numero_identifiant = factory.Faker("numerify", text="##### #####")

    context_suspicion = FuzzyChoice(ContexteSuspicion.values)
    human_involved = FuzzyChoice(HumanInvolved.values)
    description = factory.Faker("paragraph")

    commentaire = factory.Faker("paragraph")

    foyer = FuzzyChoice(Foyer.values)
    numero_adis = factory.Faker("numerify", text="#####")
    effectif_retenu = factory.Faker("pyint", min_value=0, max_value=100)
    origine_infection = FuzzyChoice(OrigineInfection.values)

    class Meta:
        model = EvenementAnimal

    class Params:
        particulier = factory.Trait(
            numero_identifiant_etablissement="",
            raison_sociale_etablissement="",
            departement_etablissement=None,
            autre_identifiant_etablissement="",
            adresse_lieu_dit_etablissement="",
            code_insee_etablissement="",
            siret_etablissement="",
            commune_etablissement="",
            pays_etablissement="",
            nom_particulier=factory.Faker("last_name", locale="fr_FR"),
            prenom_particulier=factory.LazyAttribute(
                lambda o: next(name for name in iter(fake.first_name, None) if name != o.nom_particulier)
            ),
            adresse_particulier=factory.Faker("street_address", locale="fr_FR"),
            commune_particulier=factory.Faker("city", locale="fr_FR"),
            departement_particulier=factory.SubFactory("core.factories.DepartementFactory"),
            code_insee_particulier=factory.LazyFunction(lambda: fake.numerify("#####")),
            email_particulier=factory.Faker("email"),
            telephone_particulier=factory.Faker("phone_number", locale="fr_FR"),
        )

    @factory.lazy_attribute
    def espece(self):
        if self.maladie.pk is not None:
            concernee = self.maladie.especes_concernees.order_by("name").first()
            if concernee:
                return concernee
        return EspeceFactory(is_highlighted=True)

    @factory.lazy_attribute
    def createur(self):
        return Structure.objects.get(libelle="Structure Test")

    @factory.sequence
    def numero_evenement(n):
        return n + 1

    @factory.lazy_attribute
    def date_statut_changed(self):
        return fake.date_this_decade(before_today=True)

    @factory.lazy_attribute
    def date_first_symptoms(self):
        return fake.date_this_decade(before_today=True)

    @factory.lazy_attribute
    def date_notification_adis(self):
        return fake.date_this_decade(before_today=True)

    @factory.lazy_attribute
    def date_cloture_adis(self):
        return fake.date_this_decade(before_today=True)

    @factory.lazy_attribute
    def coordinates(self):
        lat, lon = fake.local_latlng(country_code="FR", coords_only=True)
        return Point(float(lon), float(lat))

    @factory.lazy_attribute
    def date_apms(self):
        if self.maladie.needs_arrete and self.statut_animal != StatutAnimal.SAUVAGE:
            return fake.date_this_decade()

    @factory.lazy_attribute
    def date_apdi(self):
        if self.maladie.needs_arrete and self.date_apms:
            return fake.date_between(start_date=self.date_apms, end_date=self.date_apms + timedelta(days=30))

    @factory.lazy_attribute
    def date_levee(self):
        if self.maladie.needs_arrete and self.date_apdi:
            return fake.date_between(start_date=self.date_apdi, end_date=self.date_apdi + timedelta(days=30))

    @factory.lazy_attribute
    def date_nd(self):
        if self.maladie.needs_date_nd and self.statut_animal != StatutAnimal.SAUVAGE:
            return fake.date_this_decade()

    @factory.lazy_attribute
    def type_lieu(self):
        return FuzzyChoice([value for value, _ in TypeLieu.choices_for_statut_animal(self.statut_animal)]).fuzz()

    @factory.lazy_attribute
    def date_d_zero(self):
        if self.maladie.needs_dates_desinfection and self.statut_animal != StatutAnimal.SAUVAGE:
            return fake.date_this_decade()

    @factory.lazy_attribute
    def date_nd1(self):
        if self.maladie.needs_dates_desinfection and self.date_d_zero:
            return fake.date_between(
                start_date=self.date_d_zero + timedelta(days=1), end_date=self.date_d_zero + timedelta(days=30)
            )

    @factory.lazy_attribute
    def date_nd2(self):
        if self.maladie.needs_dates_desinfection and self.date_nd1:
            return fake.date_between(
                start_date=self.date_nd1 + timedelta(days=1), end_date=self.date_nd1 + timedelta(days=30)
            )

    @factory.lazy_attribute
    def mesures_controle(self):
        return random.sample(MesureDeControle.values, k=random.randint(1, 3))


class AnalyseFactory(DjangoModelFactory):
    class Meta:
        model = Analyse
        skip_postgeneration_save = True

    evenement = factory.SubFactory(EvenementAnimalFactory)
    maladie = factory.SelfAttribute("evenement.maladie")
    date_prelevement = factory.LazyFunction(lambda: fake.date_this_decade(before_today=True))
    laboratoire = factory.SubFactory(LaboratoireFactory)
    methode = factory.SubFactory(MethodeAnalyseFactory)
    resultat = FuzzyChoice(ResultatAnalyse.values)

    @factory.lazy_attribute
    def date_resultat(self):
        if self.resultat == ResultatAnalyse.EN_ATTENTE:
            return None
        return fake.date_this_decade(before_today=True)

    @factory.lazy_attribute
    def resultat_confirmation(self):
        if self.resultat == ResultatAnalyse.EN_ATTENTE:
            return False
        return random.choice([True, False])

    @factory.post_generation
    def link_methode_to_laboratoire(self, create, extracted, **kwargs):
        if create:
            self.methode.laboratoires.add(self.laboratoire)


class VeterinaireFactory(DjangoModelFactory):
    class Meta:
        model = Veterinaire
        skip_postgeneration_save = True

    evenement = factory.SubFactory(EvenementAnimalFactory)
    type_veterinaire = FuzzyChoice(TypeVeterinaire.values)
    nom_structure = factory.Faker("company")
    numero_dpe = factory.Faker("bothify", text="DPE-####")
    adresse_lieu_dit = factory.Faker("street_address")
    commune = factory.Faker("city")
    departement = factory.SubFactory(DepartementFactory)
    code_insee = factory.Faker("numerify", text="#####")
    telephone_structure = factory.Faker("phone_number", locale="fr_FR")
    courriel_structure = factory.Faker("email")
    nom = factory.Faker("last_name")
    prenom = factory.Faker("first_name")
    telephone = factory.Faker("phone_number", locale="fr_FR")
    courriel = factory.Faker("email")

    @factory.post_generation
    def especes_concernees(self, create, extracted, **kwargs):
        if create and extracted:
            self.especes_concernees.set(extracted)


class EspeceConcerneeFactory(DjangoModelFactory):
    class Meta:
        model = EspeceConcernee

    evenement = factory.SubFactory(EvenementAnimalFactory)
    espece = factory.SubFactory(EspeceFactory)
    identifiant = factory.Faker("bothify", text="ID-####")
    morts = factory.Faker("pyint", min_value=0, max_value=100)
    cas = factory.Faker("pyint", min_value=0, max_value=100)

    @factory.lazy_attribute
    def presents(self):
        if self.evenement.statut_animal != StatutAnimal.SAUVAGE:
            return fake.pyint(min_value=0, max_value=100)

    @factory.lazy_attribute
    def abattus(self):
        if self.evenement.statut_animal != StatutAnimal.SAUVAGE:
            return fake.pyint(min_value=0, max_value=100)

    @factory.lazy_attribute
    def depeuples(self):
        if self.evenement.statut_animal != StatutAnimal.SAUVAGE:
            return fake.pyint(min_value=0, max_value=100)

    @factory.lazy_attribute
    def vaccines(self):
        if self.evenement.statut_animal != StatutAnimal.SAUVAGE:
            return fake.pyint(min_value=0, max_value=100)
