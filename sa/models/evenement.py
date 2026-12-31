import datetime
from enum import auto
import functools

from django.conf import settings
from django.contrib.gis.db.models import PointField
from django.contrib.postgres.fields import ArrayField
from django.core.validators import RegexValidator
from django.db import models, transaction
from django.db.models import F, Q
from django.urls import reverse
from django.utils.functional import classproperty, lazy
from django_countries.fields import CountryField
import reversion
from reversion.models import Version

from core.mixins import (
    AllowModificationMixin,
    WithFreeLinkIdsMixin,
    WithNumeroMixin,
    lock_numero_generation,
    normalize,
)
from core.model_mixins import WithBlocCommunFieldsMixin, WithContactPermissionMixin, WithFicheDocumentPermissionMixin
from core.models import Document, LienLibre, Structure
from core.soft_delete_mixins import AllowsSoftDeleteMixin
from core.widgets import TreeselectGroup, TreeselectItem
from sa.managers import EvenementAnimalManager
from sa.models.analyse import ResultatAnalyse
from sa.models.maladie import Maladie


class Espece(models.Model):
    IDENTIFIANT_PLACEHOLDER_SAUVAGE = "SAGIR"

    name = models.CharField(max_length=255, verbose_name="Nom", unique=True)
    is_highlighted = models.BooleanField(default=False, verbose_name="Espèce courante")
    identifiant_placeholder = models.CharField(blank=True, null=True, verbose_name="Exemple d'identifiant")

    def __str__(self):
        return self.name

    @staticmethod
    def identifiant_placeholders():
        return {
            str(pk): placeholder
            for pk, placeholder in Espece.objects.exclude(identifiant_placeholder__isnull=True)
            .exclude(identifiant_placeholder="")
            .values_list("pk", "identifiant_placeholder")
        }

    @property
    def _treeselect_item(self):
        return TreeselectItem(value=self.pk, label=self.name, categorised_label=self.name, html_name_prefix=None)

    @staticmethod
    def _build_treeselect_choices(maladie=None):
        if maladie is None:
            source_queryset = Espece.objects.none()
        elif maladie.especes_concernees.exists():
            source_queryset = maladie.especes_concernees.all()
        else:
            source_queryset = Espece.objects.filter(is_highlighted=True)

        frequent_choices = [
            espece._treeselect_item for espece in source_queryset.filter(is_highlighted=True).order_by("name")
        ]
        other_choices = [
            espece._treeselect_item for espece in source_queryset.filter(is_highlighted=False).order_by("name")
        ]

        frequent_group = TreeselectGroup(
            label="Les plus fréquentes",
            choices=frequent_choices,
            categorised_label=None,
            can_expand=False,
        )
        other_group = TreeselectGroup(
            label="Autres",
            choices=other_choices,
            categorised_label=None,
        )

        return (frequent_group, other_group)

    @classmethod
    def treeselect_choices_for_maladie(cls, maladie=None):
        return lazy(functools.partial(cls._build_treeselect_choices, maladie), tuple)()

    @staticmethod
    def treeselect_choices_for_selection(selected_ids):
        """
        Selected frequent species (as "Autres" group is quite large, it is filled client-side rather than server-side generated).
        """
        selected_ids = [it for it in selected_ids if str(it).isdigit()]
        frequent_choices = [
            espece._treeselect_item for espece in Espece.objects.filter(is_highlighted=True).order_by("name")
        ]
        other_choices = [
            espece._treeselect_item
            for espece in Espece.objects.filter(is_highlighted=False, pk__in=selected_ids).order_by("name")
        ]

        frequent_group = TreeselectGroup(
            label="Les plus fréquentes",
            choices=frequent_choices,
            categorised_label=None,
        )
        other_group = TreeselectGroup(
            label="Autres",
            choices=other_choices,
            categorised_label=None,
        )
        return frequent_group, other_group

    @staticmethod
    def autres_for_virtual_list():
        return [
            {"id": pk, "name": name}
            for pk, name in Espece.objects.filter(is_highlighted=False).order_by("name").values_list("pk", "name")
        ]


class StatutAnimal(models.TextChoices):
    SAUVAGE = auto(), "Sauvage"
    DETENU = auto(), "Détenu"


class StatutEvenement(models.TextChoices):
    SUSPECT = auto(), "Suspect"
    CONFIRME = auto(), "Confirmé"
    INFIRME = auto(), "Infirmé"
    NON_RETENU = auto(), "Non retenu"


class Foyer(models.TextChoices):
    PRIMAIRE = "primaire", "Primaire"
    SECONDAIRE = "secondaire", "Secondaire"


class OrigineInfection(models.TextChoices):
    ALIMENTATION_DECHETS_ALIMENTAIRES = auto(), "Alimentation à base de déchets alimentaires"
    ALIMENTATION_PRODUITS_CRUS_AQUATIQUES = auto(), "Alimentation à base de produits crus d'origine aquatique"
    ANIMAUX_EN_TRANSIT = auto(), "Animaux en transit"
    CONTACT_ESPECES_SAUVAGES = auto(), "Contact avec des espèces sauvages"
    CONTACT_ETABLISSEMENT_VOISIN_INFECTE = auto(), "Contact avec un établissement voisin infecté"
    CONTACT_ANIMAUX_INFECTES_PATURAGE_ABREUVEMENT = (
        auto(),
        "Contact avec un ou des animaux infectés sur des lieux de pâturage ou d’abreuvement",
    )
    DEPLACEMENT_ILLEGAL_ANIMAUX = auto(), "Déplacement illégal d’animaux"
    DEPLACEMENT_LEGAL_ANIMAUX = auto(), "Déplacement légal d’animaux"
    INCONNU_OU_NON_CONCLUANT = auto(), "Inconnu ou non concluant"
    INTRODUCTION_ANIMAUX_VIVANTS = auto(), "Introduction de nouveaux animaux vivants"
    INTRODUCTION_PRODUITS_ANIMAUX_NON_VIABLES = (
        auto(),
        "Introduction de nouveaux produits d’origine animale non viables",
    )
    PROPAGATION_HORIZONTALE_EAU = auto(), "Propagation horizontale par l’eau"
    PROPAGATION_AERIENNE = auto(), "Propagation par voie aérienne"
    TRANSMISSION_VERTICALE_APPARENTE = (
        auto(),
        "Transmission verticale apparente (via des œufs ou des gamètes contaminés)",
    )
    TRANSMISSION_VERTICALE_VRAIE = auto(), "Transmission verticale vraie (via des œufs ou des gamètes infectés)"
    VECTEUR_PASSIF = auto(), "Vecteur passif de transmission (humains, véhicules, aliments, etc.)"
    VECTEURS = auto(), "Vecteurs"
    AUTRE = auto(), "Autre"


class MesureDeControle(models.TextChoices):
    # Values in English to ease the integration with ADIS system
    ANTE_AND_POST_MORTEM_INSPECTIONS = (
        "Ante and post-mortem inspections",
        "Inspections ante et post-mortem",
    )
    COMPARTMENTALISATION = "Compartmentalisation", "Compartimentation"
    CONTROL_OF_VECTORS = "Control of vectors", "Contrôle des vecteurs"
    CONTROL_OF_WILDLIFE_RESERVOIRS = (
        "Control of wildlife reservoirs",
        "Contrôle des réservoirs de la faune sauvage",
    )
    DECONTAMINATION_OF_PREMISES_DISINFECTION = (
        "Decontamination of premises / Disinfection",
        "Décontamination des locaux / désinfection",
    )
    DIPPING_SPRAYING_FOR_CONTROL_OF_VECTORS_OR_PARASITES = (
        "Dipping / Spraying for control of vectors or parasites",
        "Trempage / pulvérisation pour la lutte contre les vecteurs ou les parasites",
    )
    DISEASE_NOTIFICATION = "Disease notification", "Notification de maladie"
    DISINFECTION = "Disinfection", "Désinfection"
    DISINFECTION_DISINFESTATION = (
        "Disinfection / Disinfestation",
        "Désinfection / désinfestation",
    )
    DISINFESTATION = "Disinfestation", "Désinfestation"
    EMERGENCY_HARVEST = "Emergency harvest", "Récolte d’urgence"
    GENERAL_SURVEILLANCE = "General Surveillance", "Surveillance de routine"
    KILLING_FOR_COMMERCIAL_USE_OR_OWN_USE = (
        "Killing for commercial use or own use",
        "Abattage à des fins commerciales ou pour usage personnel",
    )
    MONITORING = "Monitoring", "Suivi"
    MOVEMENT_CONTROL = "Movement control", "Contrôle des mouvements"
    OFFICIAL_DESTRUCTION_OF_ANIMAL_PRODUCTS = (
        "Official destruction of animal products",
        "Destruction officielle des produits animaux",
    )
    OFFICIAL_DISPOSAL_OF_CARCASSES_BY_PRODUCTS_AND_WASTE = (
        "Official disposal of carcasses, by-products and waste",
        "Élimination officielle des carcasses, des sous-produits animaux et des déchets",
    )
    OFFICIAL_VACCINATION = "Official vaccination", "Vaccination officielle"
    PRECAUTIONS_AT_THE_BORDERS = (
        "Precautions at the borders",
        "Précautions aux frontières",
    )
    PROCESS_TO_INACTIVATE_THE_PATHOGENIC_AGENT = (
        "Process to inactivate the pathogenic agent in products or by-products",
        "Procédé d’inactivation de l’agent pathogène dans les produits ou sous-produits animaux",
    )
    QUARANTINE = "Quarantine", "Quarantaine"
    SCREENING = "Screening", "Dépistage"
    SELECTIVE_KILLING_AND_DISPOSAL = (
        "Selective killing and disposal",
        "Abattage sanitaire sélectif (dépeuplement partiel)",
    )
    STAMPING_OUT = (
        "Stamping out",
        "Abattage sanitaire (dépeuplement)",
    )
    SURVEILLANCE_OUTSIDE_THE_RESTRICTED_ZONE = (
        "Surveillance outside the restricted zone",
        "Surveillance en dehors de la zone de restriction",
    )
    SURVEILLANCE_WITHIN_THE_RESTRICTED_ZONE = (
        "Surveillance within the restricted zone",
        "Surveillance à l’intérieur de la zone de restriction",
    )
    TARGETED_SURVEILLANCE = "Targeted Surveillance", "Surveillance ciblée"
    TRACEABILITY = "Traceability", "Traçabilité"
    TREATMENT = "Treatment", "Traitement"
    VACCINATION = "Vaccination", "Vaccination"
    VACCINATION_IN_RESPONSE_TO_THE_OUTBREAKS = (
        "Vaccination in response to the outbreak(s)",
        "Vaccination en réponse à un ou plusieurs foyers",
    )
    VACCINATION_PROHIBITED = "Vaccination prohibited", "Vaccination interdite"
    VECTOR_SURVEILLANCE = "Vector surveillance", "Surveillance vectorielle"
    ZONING = "Zoning", "Zonage"

    @classproperty
    def sorted_choices(cls):
        return sorted(cls.choices, key=lambda choice: normalize(choice[1]))


class TypeLieu(models.TextChoices):
    APIARY = "Apiary", "Ruche"
    BACKYARD = "Backyard", "Basse-cour"
    FARM = (
        "Farm (terrestrial or aquatic, including educational farm, excluding backyard)",
        "Élevage (terrestre ou aquatique, y compris ferme pédagogique, hors basse-cour)",
    )
    LIVESTOCK_MARKET_FAIR_EXHIBITION_TRANSPORT = (
        "Livestock market - fair - exhibition - transport",
        "Marché aux bestiaux - foire - exposition - transport",
    )
    NATURAL_PARK_NATURE_RESERVE_GAME_PARK = (
        "Natural park - nature reserve - game park",
        "Forêt - parc naturel - réserve - parc de chasse",
    )
    NOT_APPLICABLE = "Not applicable", "Non applicable"
    OTHER = "Other", "Autre"
    RIVER_SYSTEM_RUNNING_WATERS = "River system - running waters", "Réseau hydrographique - eaux courantes"
    SHELLFISH_BED = "Shellfish bed", "Banc de coquillage"
    SLAUGHTERHOUSE = "Slaughterhouse", "Abattoir"
    ZOO = "Zoo", "Parc zoologique"

    @classproperty
    def choices_detenu(cls):
        members = (
            cls.APIARY,
            cls.BACKYARD,
            cls.FARM,
            cls.LIVESTOCK_MARKET_FAIR_EXHIBITION_TRANSPORT,
            cls.NATURAL_PARK_NATURE_RESERVE_GAME_PARK,
            cls.NOT_APPLICABLE,
            cls.OTHER,
            cls.SLAUGHTERHOUSE,
            cls.ZOO,
        )
        return sorted(((member.value, member.label) for member in members), key=lambda choice: normalize(choice[1]))

    @classproperty
    def choices_sauvage(cls):
        members = (
            cls.NATURAL_PARK_NATURE_RESERVE_GAME_PARK,
            cls.NOT_APPLICABLE,
            cls.OTHER,
            cls.RIVER_SYSTEM_RUNNING_WATERS,
            cls.SHELLFISH_BED,
        )
        return sorted(((member.value, member.label) for member in members), key=lambda choice: normalize(choice[1]))

    @classmethod
    def choices_for_statut_animal(cls, statut_animal):
        if statut_animal == StatutAnimal.DETENU:
            return cls.choices_detenu
        return cls.choices_sauvage


class ContexteSuspicion(models.TextChoices):
    ANALYTIQUE = auto(), "Analytique"
    CLINIQUE = auto(), "Clinique"


class HumanInvolved(models.TextChoices):
    OUI = auto(), "Oui"
    NON = auto(), "Non"
    NE_SAIS_PAS = auto(), "Je ne sais pas"


class TypeDetenteur(models.TextChoices):
    ETABLISSEMENT = "etablissement", "Établissement"
    PARTICULIER = "particulier", "Particulier"


LIGHT_DISPLAY_HIDDEN_FIELDS = (
    "context_suspicion",
    "date_first_symptoms",
    "human_involved",
    "description",
    "commentaire",
    "date_apms",
    "date_apdi",
    "date_levee",
    "date_d_zero",
    "date_nd1",
    "date_nd2",
    "date_nd",
    "foyer",
    "numero_adis",
    "date_notification_adis",
    "date_cloture_adis",
    "effectif_retenu",
    "origine_infection",
    "mesures_controle",
)


@reversion.register(follow=["analyses", "veterinaires", "especes_exposees"])
class EvenementAnimal(
    AllowsSoftDeleteMixin,
    WithNumeroMixin,
    AllowModificationMixin,
    WithContactPermissionMixin,
    WithFicheDocumentPermissionMixin,
    WithBlocCommunFieldsMixin,
    WithFreeLinkIdsMixin,
    models.Model,
):
    objects = EvenementAnimalManager()

    # Common fields for event handling
    statut_evenement = models.CharField(
        max_length=100,
        choices=StatutEvenement.choices,
        verbose_name="Statut de l'événement",
        null=False,
    )
    date_statut_changed = models.DateField(verbose_name="Date à prendre en compte pour le changement de statut")
    createur = models.ForeignKey(Structure, on_delete=models.PROTECT, verbose_name="Structure créatrice")
    date_creation = models.DateTimeField(auto_now_add=True, verbose_name="Date de création")
    date_publication = models.DateTimeField(verbose_name="Date de publication", blank=True, null=True)
    bsa_notified = models.BooleanField(default=False, verbose_name="Le BSA a reçu un email sur l'événement")
    decert_id = models.CharField(max_length=255, verbose_name="N° de la fiche dans DECERT", blank=True)
    import_id = models.CharField(max_length=255, verbose_name="N° identifiant unique dans l'import", blank=True)
    csv_import = models.ForeignKey(
        "sa.Import",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="evenements",
        verbose_name="Import ayant créé l'événement",
    )

    # Fields that determines the evenement global setup
    maladie = models.ForeignKey(Maladie, on_delete=models.PROTECT, related_name="cases", null=False)
    espece = models.ForeignKey(Espece, on_delete=models.PROTECT, related_name="cases", null=False)
    statut_animal = models.CharField(
        max_length=100,
        choices=StatutAnimal.choices,
        verbose_name="Statut de l'animal",
        null=False,
    )

    # Détenteur block
    numero_identifiant_etablissement = models.CharField(
        max_length=255, verbose_name="N° identifiant", blank=False, null=True
    )
    raison_sociale_etablissement = models.CharField(
        max_length=100, verbose_name="Raison sociale", blank=True, null=True
    )
    departement_etablissement = models.ForeignKey(
        "core.Departement",
        on_delete=models.PROTECT,
        verbose_name="Département",
        blank=True,
        null=True,
        related_name="sa_evenements_etablissements",
    )
    autre_identifiant_etablissement = models.CharField(
        max_length=255, verbose_name="Autre identifiant / Numagrit", blank=True, null=True
    )
    adresse_lieu_dit_etablissement = models.CharField(max_length=255, verbose_name="Adresse ou lieu-dit", blank=True)
    code_insee_etablissement = models.CharField(
        max_length=5,
        blank=True,
        verbose_name="Code INSEE",
        validators=[
            RegexValidator(
                regex=settings.RE_INSEE_CODE,
                message="Le code INSEE doit contenir exactement 5 chiffres",
                code="invalid_code_insee",
            ),
        ],
    )
    siret_etablissement = models.CharField(
        max_length=14,
        verbose_name="SIRET",
        blank=True,
        validators=[
            RegexValidator(
                regex="^[0-9]{14}$",
                message="Le SIRET doit contenir exactement 14 chiffres",
                code="invalid_siret",
            ),
        ],
    )
    commune_etablissement = models.CharField(max_length=100, verbose_name="Commune", blank=True)
    pays_etablissement = CountryField(null=True, blank=True)

    nom_particulier = models.CharField(max_length=255, verbose_name="Nom", null=True)
    prenom_particulier = models.CharField(max_length=255, blank=True, verbose_name="Prénom")
    adresse_particulier = models.CharField(max_length=255, verbose_name="Adresse", blank=True)
    commune_particulier = models.CharField(max_length=100, verbose_name="Commune", blank=True)
    departement_particulier = models.ForeignKey(
        "core.Departement",
        on_delete=models.PROTECT,
        verbose_name="Département",
        blank=True,
        null=True,
        related_name="sa_evenements_particuliers",
    )
    code_insee_particulier = models.CharField(
        max_length=5,
        blank=True,
        verbose_name="Code INSEE",
        validators=[
            RegexValidator(
                regex=settings.RE_INSEE_CODE,
                message="Le code INSEE doit contenir exactement 5 chiffres",
                code="invalid_code_insee",
            ),
        ],
    )
    email_particulier = models.EmailField(blank=True, verbose_name="Courriel")
    telephone_particulier = models.CharField(max_length=20, blank=True, verbose_name="Numéro de téléphone")

    # Localisation block
    adresse_lieu_dit = models.CharField(max_length=255, verbose_name="Adresse ou lieu-dit", blank=True)
    commune = models.CharField(max_length=100, verbose_name="Commune", blank=True)
    code_insee = models.CharField(
        max_length=5,
        blank=True,
        verbose_name="Code INSEE de la commune",
        validators=[
            RegexValidator(
                regex=settings.RE_INSEE_CODE,
                message="Le code INSEE doit contenir exactement 5 chiffres",
                code="invalid_code_insee",
            ),
        ],
    )
    departement = models.ForeignKey(
        "core.Departement",
        on_delete=models.PROTECT,
        verbose_name="Département",
        blank=True,
        null=True,
        related_name="sa_evenements_localisation",
    )
    numero_identifiant = models.CharField(
        max_length=255,
        verbose_name="Identifiant parcelle, culture",
        blank=True,
    )
    type_lieu = models.CharField(
        max_length=100,
        choices=TypeLieu.choices,
        verbose_name="Type de lieu",
        null=False,
    )
    coordinates = PointField(verbose_name="Coordonnées", null=False)

    # Contexte de la suspicion
    context_suspicion = models.CharField(
        max_length=100,
        choices=ContexteSuspicion.choices,
        verbose_name="Contexte de la suspicion",
        null=True,
        blank=True,
    )
    date_first_symptoms = models.DateField(verbose_name="Date d'apparition des éventuels 1ers symptômes", null=True)
    human_involved = models.CharField(
        max_length=100,
        choices=HumanInvolved.choices,
        verbose_name="Humains exposés pour lesquels des actions sont engagées ?",
        null=True,
        blank=True,
    )
    description = models.TextField(verbose_name="Description de la situation", blank=True)

    # Enquête épidémiologique
    commentaire = models.TextField(verbose_name="Commentaire", blank=True)

    # Mesures
    date_apms = models.DateField(verbose_name="Date APMS", null=True, blank=True)
    date_apdi = models.DateField(verbose_name="Date APDI", null=True, blank=True)
    date_levee = models.DateField(verbose_name="Date levée APMS ou APDI", null=True, blank=True)

    date_d_zero = models.DateField(verbose_name="Date D zéro", null=True, blank=True)
    date_nd1 = models.DateField(verbose_name="Date ND1", null=True, blank=True)
    date_nd2 = models.DateField(verbose_name="Date ND2", null=True, blank=True)
    date_nd = models.DateField(verbose_name="Date ND", null=True, blank=True)

    # Adis
    foyer = models.CharField(
        max_length=100,
        choices=Foyer.choices,
        verbose_name="Foyer",
        blank=True,
    )
    numero_adis = models.CharField(max_length=255, verbose_name="Numéro ADIS", blank=True)
    date_notification_adis = models.DateField(
        verbose_name="Date de notification ADIS",
        null=True,
        blank=True,
    )
    date_cloture_adis = models.DateField(
        verbose_name="Date clôture ADIS",
        null=True,
        blank=True,
    )
    effectif_retenu = models.IntegerField(
        verbose_name="Effectif retenu notification ADIS",
        null=True,
        blank=True,
    )
    origine_infection = models.CharField(
        max_length=100,
        choices=OrigineInfection.choices,
        verbose_name="Origine de l'infection",
        blank=True,
    )
    mesures_controle = ArrayField(
        models.CharField(max_length=255, choices=MesureDeControle.choices),
        default=list,
        blank=True,
    )

    # Typage
    typage = models.ForeignKey(
        "sa.Typage",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="evenements",
        verbose_name="Typage",
    )
    typage_champ_libre = models.CharField(max_length=255, blank=True, verbose_name="Typage complémentaire")

    evenement_source = models.ForeignKey(
        "self",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="evenements_enfants",
        verbose_name="Événement source",
    )

    @classmethod
    def _get_annee_and_numero(cls, acronym):
        lock_numero_generation(f"sa.numero.{acronym}")
        annee_courante = datetime.datetime.now().year
        last_fiche = (
            cls._base_manager.filter(numero_annee=annee_courante, maladie__acronym=acronym)
            .order_by("-numero_evenement")
            .first()
        )
        numero_evenement = last_fiche.numero_evenement + 1 if last_fiche else 1
        return annee_courante, numero_evenement

    document_types_with_notifications = [
        Document.TypeDocument.RAPPORT_ANALYSE,
        Document.TypeDocument.RAPPORT_ENQUETE_EPIDEMIOLOGIQUE,
        Document.TypeDocument.DOSSIER_INDEMNISATION,
    ]

    @property
    def numero(self):
        return f"{self.maladie.acronym}-{self.numero_annee}.{self.numero_evenement}"

    def __str__(self):
        return self.numero

    def save(self, *args, **kwargs):
        with transaction.atomic():
            if not self.numero_annee and not self.numero_evenement:
                annee, numero = EvenementAnimal._get_annee_and_numero(self.maladie.acronym)
                self.numero_annee = annee
                self.numero_evenement = numero
            super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("sa:evenement-animal-details", kwargs={"pk": self.pk})

    def get_update_url(self):
        return reverse("sa:evenement-animal-update", kwargs={"pk": self.pk})

    @classmethod
    def get_list_url(cls):
        return reverse("sa:evenement-liste")

    @property
    def latest_version(self):
        return (
            Version.objects.get_for_object(self)
            .select_related("revision")
            .select_related("revision__user__agent__structure")
            .first()
        )

    @property
    def show_mesures_block(self):
        if self.statut_animal == StatutAnimal.SAUVAGE:
            return False
        return any(
            [
                self.maladie.show_mesures_first_row,
                self.maladie.show_mesures_second_row,
                self.maladie.show_mesures_third_row,
            ]
        )

    def get_prefetch_for_revision_list_view(self):
        return [
            ("_prefetched_analyses", self.analyses.all()),
            ("_prefetched_veterinaires", self.veterinaires.all()),
            ("_prefetched_especes_exposees", self.especes_exposees.all()),
        ]

    def publish(self):
        from sa.notifications import notify_bsa

        super().publish()
        notify_bsa(self)

    def get_publish_success_message(self):
        return "Évènement publié avec succès"

    @property
    def mesures_controle_labels(self):
        return ", ".join(label for value, label in MesureDeControle.sorted_choices if value in self.mesures_controle)

    def get_allowed_document_types(self):
        return [
            Document.TypeDocument.FICHE_SIGNALEMENT,
            Document.TypeDocument.PHOTOGRAPHIE,
            Document.TypeDocument.RAPPORT_ANALYSE,
            Document.TypeDocument.RAPPORT_INSPECTION,
            Document.TypeDocument.COMPTE_RENDU_BILAN,
            Document.TypeDocument.RAPPORT_ENQUETE_EPIDEMIOLOGIQUE,
            Document.TypeDocument.CARTOGRAPHIE,
            Document.TypeDocument.ARRETE,
            Document.TypeDocument.AUTRE_DECISION_ADMINISTRATIVE,
            Document.TypeDocument.DOSSIER_INDEMNISATION,
            Document.TypeDocument.DOSSIER_PRESTATION_ELEVEUR,
            Document.TypeDocument.CERTIFICAT_SANITAIRE,
            Document.TypeDocument.DOCUMENT_TRACABILITE,
            Document.TypeDocument.REGLEMENTATION,
            Document.TypeDocument.COURRIER,
            Document.TypeDocument.MESURES_SURVEILLANCE_LUTTE,
            Document.TypeDocument.COMMUNIQUE_PRESSE,
            Document.TypeDocument.AUTRE,
        ]

    def _user_can_interact(self, user):
        return not self.is_cloture and self.can_user_access(user)

    def get_email_subject(self):
        return f"Événement animal {self.numero}"

    def get_short_email_display_name(self):
        return f"Événement animal {self.numero}"

    def get_long_email_display_name(self):
        return f"{self.get_short_email_display_name()} {self.get_long_email_display_name_suffix()}"

    def get_long_email_display_name_as_html(self):
        return f"<b>{self.get_short_email_display_name()}</b> {self.get_long_email_display_name_suffix()}"

    def get_long_email_display_name_suffix(self):
        return f"(Maladie : {self.maladie.name} / Espéce : {self.espece.name})"

    def get_crdi_form(self):
        from sa.forms.message import CompteRenduDemandeInterventionForm

        return CompteRenduDemandeInterventionForm

    @property
    def limit_contacts_to_user_from_app(self):
        return "sa"

    def can_user_delete(self, user):
        return self.can_user_access(user)

    def get_soft_delete_confirm_title(self):
        return f"Supprimer l'événement animal {self.numero}"

    def get_soft_delete_success_message(self):
        return f"L’événement {self.numero} a bien été supprimé."

    def get_cloture_confirm_message(self):
        return f"L'événement n°{self.numero} a bien été clôturé."

    @functools.cached_property
    def has_light_display(self):
        # Falls back to the full display when a hidden block holds data
        if not self.maladie.allows_light_display:
            return False
        return not (
            any(getattr(self, field) not in (None, "", []) for field in LIGHT_DISPLAY_HIDDEN_FIELDS)
            or self.especes_exposees.exists()
            or self.veterinaires.exists()
            or LienLibre.objects.for_object(self).exists()
        )

    @property
    def show_detenteur_block(self):
        return self.statut_animal == StatutAnimal.DETENU

    @property
    def show_especes_concernees_detenu_fields(self):
        return self.statut_animal != StatutAnimal.SAUVAGE

    @property
    def date_first_symptoms_label(self):
        if self.statut_animal == StatutAnimal.SAUVAGE:
            return "Date de la suspicion"
        return self._meta.get_field("date_first_symptoms").verbose_name

    @property
    def typage_niveau_2(self):
        return self.typage.valeur_niveau_2 if self.typage_id else ""

    @property
    def typage_niveau_3(self):
        return self.typage.valeur_niveau_3 if self.typage_id else ""

    @property
    def typage_niveau_2_intitule(self):
        return self.maladie.intitule_typage_niveau_2

    @property
    def typage_niveau_3_intitule(self):
        return self.maladie.intitule_typage_niveau_3

    @property
    def latitude(self):
        return self.coordinates.y if self.coordinates else None

    @property
    def longitude(self):
        return self.coordinates.x if self.coordinates else None

    @property
    def displayed_commune(self):
        if not self.commune:
            return None
        return f"{self.commune} ({self.code_insee})" if self.code_insee else self.commune

    @property
    def displayed_especes(self):
        return ", ".join([espece.str_with_identifiant for espece in self.especes_exposees.all()])

    @property
    def detected_maladies_without_evenement_enfant(self):
        """
        Maladies différentes de celle de l'événement détectées par une analyse, pour lesquelles aucun
        événement enfant n'a encore été créé depuis cet événement.
        """
        return (
            Maladie.objects.filter(analyses__evenement=self, analyses__resultat=ResultatAnalyse.DETECTE)
            .exclude(pk=self.maladie_id)
            .exclude(pk__in=self.evenements_enfants.values("maladie"))
            .distinct()
            .order_by("name")
        )

    @property
    def maladie_str_with_typage(self):
        name_without_precisions = self.maladie.name
        if "(" in name_without_precisions:
            name_without_precisions, _ = name_without_precisions.rsplit("(", 1)
        name_without_precisions = name_without_precisions.strip()

        typage_values = [
            value for value in (self.typage_niveau_2, self.typage_niveau_3, self.typage_champ_libre) if value
        ]
        if typage_values:
            return f"{name_without_precisions} ({', '.join(typage_values)})"
        return name_without_precisions

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    ~models.Q(statut_animal=StatutAnimal.DETENU)
                    | (
                        (
                            ~models.Q(numero_identifiant_etablissement="")
                            & models.Q(numero_identifiant_etablissement__isnull=False)
                            & (models.Q(nom_particulier="") | models.Q(nom_particulier__isnull=True))
                        )
                        | (
                            (
                                models.Q(numero_identifiant_etablissement="")
                                | models.Q(numero_identifiant_etablissement__isnull=True)
                            )
                            & ~models.Q(nom_particulier="")
                            & models.Q(nom_particulier__isnull=False)
                        )
                    )
                ),
                name="evenementanimal_detenteur_etablissement_or_particulier",
                violation_error_message=(
                    "Un détenteur établissement ou un détenteur particulier doit être renseigné (l'un ou l'autre)"
                ),
            ),
            models.CheckConstraint(
                condition=(
                    (
                        models.Q(statut_animal=StatutAnimal.DETENU)
                        & models.Q(type_lieu__in=[value for value, _ in TypeLieu.choices_detenu])
                    )
                    | (
                        models.Q(statut_animal=StatutAnimal.SAUVAGE)
                        & models.Q(type_lieu__in=[value for value, _ in TypeLieu.choices_sauvage])
                    )
                ),
                name="evenementanimal_type_lieu_consistent_with_statut_animal",
                violation_error_message="Le type de lieu n'est pas compatible avec le statut de l'animal sélectionné",
            ),
            models.CheckConstraint(
                condition=(
                    (Q(date_d_zero__isnull=True) | Q(date_nd1__isnull=True) | Q(date_d_zero__lte=F("date_nd1")))
                    & (Q(date_nd1__isnull=True) | Q(date_nd2__isnull=True) | Q(date_nd1__lte=F("date_nd2")))
                    & (Q(date_d_zero__isnull=True) | Q(date_nd2__isnull=True) | Q(date_d_zero__lte=F("date_nd2")))
                ),
                name="evenementanimal_dates_desinfection_order",
                violation_error_message="Les dates D0, ND1 et ND2 doivent respecter l'ordre D0 ≤ ND1 ≤ ND2.",
            ),
            models.CheckConstraint(
                condition=(
                    (Q(date_apms__isnull=True) | Q(date_apdi__isnull=True) | Q(date_apms__lte=F("date_apdi")))
                    & (Q(date_apdi__isnull=True) | Q(date_levee__isnull=True) | Q(date_apdi__lte=F("date_levee")))
                    & (Q(date_apms__isnull=True) | Q(date_levee__isnull=True) | Q(date_apms__lte=F("date_levee")))
                ),
                name="evenementanimal_dates_arretes_order",
                violation_error_message="Les dates APMS, APDI et levée doivent respecter l'ordre APMS ≤ APDI ≤ levée.",
            ),
            models.CheckConstraint(
                condition=(
                    ~models.Q(statut_animal=StatutAnimal.SAUVAGE)
                    | (
                        Q(date_apms__isnull=True)
                        & Q(date_apdi__isnull=True)
                        & Q(date_levee__isnull=True)
                        & Q(date_d_zero__isnull=True)
                        & Q(date_nd1__isnull=True)
                        & Q(date_nd2__isnull=True)
                        & Q(date_nd__isnull=True)
                    )
                ),
                name="evenementanimal_no_mesures_gestion_when_sauvage",
                violation_error_message=(
                    "Les dates des mesures de gestion ne peuvent pas être renseignées pour un animal sauvage"
                ),
            ),
        ]
