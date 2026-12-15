import csv
import tempfile

from django.core.files import File
from django.db.models import Prefetch

from core.export import BaseExport
from core.models import Export
from core.notifications import notify_export_is_ready
from sa.models import Analyse, EspeceConcernee, EvenementAnimal, Veterinaire


class SaExport(BaseExport):
    evenement_fields = [
        (
            "__str__",
            "Identifiant fiche Sèves",
        ),
        ("decert_id", "Identifiant fiche DECERT"),
        ("get_readable_etat_for_csv", "État de la fiche"),
        ("createur", "Structure créatrice"),
        ("maladie", "Maladie suspectée"),
        ("espece", "Espèce concernée"),
        ("statut_animal", "Statut de l’animal"),
        ("date_creation", "Date de création"),
        ("statut_evenement", "Statut de l’événement"),
        ("date_statut_changed", "Date d’effet du statut"),
        ("date_publication", "Date de publication"),
        ("numero_identifiant_etablissement", "Établissement - N° identifiant"),
        ("autre_identifiant_etablissement", "Établissement - Autre identifiant / Numagrit"),
        ("siret_etablissement", "Établissement - SIRET"),
        ("raison_sociale_etablissement", "Établissement - Raison sociale"),
        ("adresse_lieu_dit_etablissement", "Établissement - Adresse ou lieu-dit"),
        ("commune_etablissement", "Établissement - Commune"),
        ("departement_etablissement", "Établissement - Département"),
        ("code_insee_etablissement", "Établissement - Code INSEE"),
        ("pays_etablissement", "Établissement - Pays"),
        ("nom_particulier", "Particulier - Nom"),
        ("prenom_particulier", "Particulier - Prénom"),
        ("adresse_particulier", "Particulier - Adresse ou lieu-dit"),
        ("commune_particulier", "Particulier - Commune"),
        ("departement_particulier", "Particulier - Département"),
        ("code_insee_particulier", "Particulier - Code INSEE"),
        ("email_particulier", "Particulier - Courriel"),
        ("telephone_particulier", "Particulier - Numéro de téléphone"),
        ("adresse_lieu_dit", "Foyer - Adresse ou lieu-dit"),
        ("commune", "Foyer - Commune"),
        ("departement", "Foyer - Département"),
        ("numero_identifiant", "Foyer - Identifiant parcelle"),
        ("type_lieu", "Foyer - Type de lieu"),
        ("latitude", "Foyer - Latitude"),
        ("longitude", "Foyer - Longitude"),
    ]

    espece_concernee_fields = [
        ("espece__name", "Espèces concernées et exposées - Espèce"),
        ("identifiant", "Espèces concernées et exposées - Identifiant"),
        ("situation_unite_regle__full_name", "Espèces concernées et exposées - Description du site de détention"),
        ("presents", "Espèces concernées et exposées - Présents"),
        ("morts", "Espèces concernées et exposées - Morts"),
        ("cas", "Espèces concernées et exposées - Suspects"),
        ("abattus", "Espèces concernées et exposées - Abattus"),
        ("depeuples", "Espèces concernées et exposées - Dépeuplés/euthanasiés"),
        ("vaccines", "Espèces concernées et exposées - Vaccinés"),
    ]

    contexte_fields = [
        ("context_suspicion", "Contexte de la suspicion"),
        ("date_first_symptoms", "Date d’apparition des éventuels premiers symptômes"),
        ("human_involved", "Humains exposés pour lesquels des actions sont engagées ?"),
        ("description", "Description de la situation"),
    ]

    analyse_fields = [
        ("maladie", "Analyse - Maladie"),
        ("date_prelevement", "Analyse - Date du prélèvement"),
        ("laboratoire__name", "Analyse - Laboratoire"),
        ("resultat", "Analyse - Résultat"),
        ("date_resultat", "Analyse - Date du résultat"),
        ("methode__libelle", "Analyse - Méthode"),
        ("resultat_confirmation", "Analyse - Résultat valant confirmation"),
    ]

    typage_fields = [
        ("valeur_niveau_2", "Typage - Niveau 2"),
        ("valeur_niveau_3", "Typage - Niveau 3"),
    ]
    typage_extra_fields = [
        ("typage_champ_libre", "Typage - Champ libre"),
    ]

    veterinaire_fields = [
        ("type_veterinaire", "Structure vétérinaire - Type"),
        ("nom_structure", "Structure vétérinaire - Nom de la structure"),
        ("numero_dpe", "Structure vétérinaire - N° DPE"),
        ("adresse_lieu_dit", "Structure vétérinaire - Adresse ou lieu-dit"),
        ("commune", "Structure vétérinaire - Commune"),
        ("departement", "Structure vétérinaire - Département"),
        ("code_insee", "Structure vétérinaire - Code INSEE"),
        ("telephone_structure", "Structure vétérinaire - Numéro de téléphone"),
        ("courriel_structure", "Structure vétérinaire - Courriel"),
        ("nom", "Vétérinaire - Nom"),
        ("prenom", "Vétérinaire - Prénom"),
        ("telephone", "Vétérinaire - Numéro de téléphone"),
        ("courriel", "Vétérinaire - Courriel"),
        ("displayed_especes", "Vétérinaire - Espèces"),
    ]

    extra_fields = [
        ("list_of_linked_objects_as_str", "Événements liés"),
        ("commentaire", "Commentaire"),
        ("date_apms", "Date APMS"),
        ("date_apdi", "Date APDI"),
        ("date_levee", "Date de levée APMS ou APDI"),
        ("date_nd1", "Date ND1"),
        ("date_nd2", "Date ND2"),
        ("date_d_zero", "Date D zéro"),
        ("date_nd", "Date ND"),
        ("foyer", "ADIS - Type de foyer"),
        ("numero_adis", "ADIS - Numéro ADIS"),
        ("date_notification_adis", "ADIS - Date de notification ADIS"),
        ("date_cloture_adis", "ADIS - Date de clôture ADIS"),
        ("effectif_retenu", "ADIS - Effectif retenu notification ADIS"),
        ("origine_infection", "ADIS - Origine de l’infection"),
        ("mesures_controle", "ADIS - Mesures de contrôle mises en œuvre"),
    ]

    def get_fieldnames(self):
        analyse_fieldnames = [
            header.replace(" - ", f" {i} - ") for i in range(1, 4) for value, header in self.analyse_fields
        ]
        headers = [
            header for _, header in (self.evenement_fields + self.espece_concernee_fields + self.contexte_fields)
        ]
        headers += analyse_fieldnames
        headers += [
            h for _, h in (self.typage_fields + self.typage_extra_fields + self.veterinaire_fields + self.extra_fields)
        ]
        return headers

    def get_evenement_data(self, instance: EvenementAnimal, espece_concernee):
        result = {}
        result = self.add_data(result, instance, self.evenement_fields)
        if espece_concernee:
            result = self.add_data(result, espece_concernee, self.espece_concernee_fields)
        result = self.add_data(result, instance, self.contexte_fields)

        analyses = instance.analyses.all()
        if espece_concernee:
            analyses = [analyse for analyse in analyses if analyse.espece_concernee_id == espece_concernee.pk]
        for i, analyse in enumerate(analyses[:3]):
            analyse_fields = [(value, header.replace(" - ", f" {i + 1} - ")) for value, header in self.analyse_fields]
            result = self.add_data(result, analyse, analyse_fields)

        result = self.add_data(result, instance.typage, self.typage_fields)
        result = self.add_data(result, instance, self.typage_extra_fields)

        if espece_concernee:
            veterinaire = next(iter(espece_concernee.veterinaires.all()), None)
            if veterinaire:
                result = self.add_data(result, veterinaire, self.veterinaire_fields)

        result = self.add_data(result, instance, self.extra_fields)
        return result

    def get_queryset(self, task):
        contact = task.user.agent.structure.contact_set.get()
        veterinaires = Veterinaire.objects.select_related("departement").prefetch_related(
            Prefetch("especes_concernees", queryset=EspeceConcernee.objects.select_related("espece"))
        )
        especes_exposees = EspeceConcernee.objects.select_related("espece", "situation_unite_regle").prefetch_related(
            Prefetch("veterinaires", queryset=veterinaires)
        )
        return (
            EvenementAnimal.objects.filter(id__in=task.object_ids)
            .select_related(
                "createur",
                "maladie",
                "espece",
                "typage",
                "departement",
                "departement_etablissement",
                "departement_particulier",
            )
            .prefetch_related(
                Prefetch(
                    "analyses",
                    queryset=Analyse.objects.select_related("laboratoire", "methode", "maladie"),
                ),
                Prefetch("especes_exposees", queryset=especes_exposees),
            )
            .with_fin_de_suivi(contact)
        )

    def get_lines_from_instance(self, instance: EvenementAnimal):
        espece_exposees = instance.especes_exposees.all()
        if espece_exposees:
            for espece_concernee in instance.especes_exposees.all():
                yield self.get_evenement_data(instance, espece_concernee)
        else:
            yield self.get_evenement_data(instance, None)

    def export(self, task_id):
        task = Export.objects.select_related("user__agent__structure").get(id=task_id)
        if task.task_done is True:
            return

        queryset = self.get_queryset(task)
        fieldnames = self.get_fieldnames()
        with tempfile.NamedTemporaryFile(mode="w+", newline="", delete=False) as tmp:
            writer = csv.DictWriter(
                tmp,
                fieldnames=fieldnames,
                quoting=csv.QUOTE_ALL,
                doublequote=True,
            )
            writer.writeheader()

            for obj in queryset:
                for line in self.get_lines_from_instance(obj):
                    writer.writerow(line)

            tmp.flush()
            with open(tmp.name, "rb") as read_file:
                task.file.save("export_sa.csv", File(read_file))

            task.task_done = True
            task.save()
            notify_export_is_ready(task, object=queryset[0])
