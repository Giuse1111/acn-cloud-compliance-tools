#!/usr/bin/env python3

import boto3    
from botocore.exceptions import BotoCoreError, ClientError
import typing   
import json     
import os      
import sys     
from datetime import datetime, timezone, timedelta     
from mooncloud_driver import abstract_probe, atom, result, entrypoint   


class Probe(abstract_probe.AbstractProbe):
    def __init__(self):
        super().__init__()
        self.partial_results: dict = {}   # Risultati parziali dei singoli step/controlli
        self.failed_tests: list = []      # Elenco sintetico dei test falliti (per aggregazione finale)
        self.vault_name: str = "Default"
        self.job_time_window_hours: int = 24
        self.enable_debug: bool = False
        self.restore_resource_type_filter: str | None = None
        self._region: str = "eu-west-1"

        self.session = None
        self.backup_client = None
        self.kms_client = None

    def requires_credential(self):
        return True

    def _build_boto3_session(self):
        """
        Crea una sessione boto3 usando le credenziali fornite dalla Dashboard.
        """
        cred = (self.config.credential or {})
        ak = cred.get("access_key")
        sk = cred.get("secret_key")
        st = cred.get("session_token") or None

        if not ak or not sk:
            # uniformiamo alle eccezioni catturate in atoms()
            raise AssertionError("Credenziali AWS mancanti/incomplete: servono 'access_key' e 'secret_key'")

        # Costruzione della sessione localizzata sulla regione "interna"
        self.session = boto3.session.Session(
            aws_access_key_id=ak,
            aws_secret_access_key=sk,
            aws_session_token=st,
            region_name=self._region,
        )

    def parse_input(self, inputs=None):
        """
        Legge e valida i parametri dal file input.json (sezione config),
        poi costruisce la sessione boto3 e inizializza i client AWS da usare
        in tutti i controlli successivi.
        """
        cfg = (self.config.input or {}).get("config", {})
        if not isinstance(cfg, dict):
            raise AssertionError("input.config mancante o non valido (atteso oggetto JSON)")

        # Allineamento 1:1 con lo schema.json
        self.vault_name = cfg.get("vault_name", "Default")
        try:
            self.job_time_window_hours = int(cfg.get("job_time_window_hours", 24))
        except Exception:
            raise AssertionError("Parametro 'job_time_window_hours' non numerico")

        self.enable_debug = bool(cfg.get("enable_debug", False))
        self.restore_resource_type_filter = cfg.get("restore_resource_type_filter") or None
        self.auth_mode = cfg.get("auth_mode", "env")  # solo descrittivo

        # Sessione e client basati sulle credenziali della Dashboard
        self._build_boto3_session()
        self.backup_client = self.session.client("backup")
        self.kms_client = self.session.client("kms")

        # Validazioni base
        if not self.vault_name or not isinstance(self.vault_name, str):
            raise AssertionError("Parametro 'vault_name' mancante o non valido")
        if self.job_time_window_hours <= 0:
            raise AssertionError("Parametro 'job_time_window_hours' deve essere > 0")

        return None


    # Verifica la presenza di piani di backup configurati su AWS e almeno una regola con retention
    def test_backup_plans(self, inputs=None):
        try:
            # Richiede la lista di tutti i backup plan configurati nell'account AWS
            response = self.backup_client.list_backup_plans()

            # Estrae l'elenco dei piani trovati (lista di dizionari)
            plans = response.get('BackupPlansList', [])

            # Inizializza la lista che conterrà i dettagli dei piani validi
            results = []

            # Cicla su ogni piano trovato per raccogliere informazioni
            for plan in plans:
                plan_id = plan['BackupPlanId']  # ID univoco del piano
                plan_name = plan['BackupPlanName']  # Nome leggibile del piano
                creation_date = plan.get('CreationDate')  # Data di creazione del piano

                # Ottiene i dettagli completi del piano (inclusi i criteri di backup)
                plan_detail = self.backup_client.get_backup_plan(BackupPlanId=plan_id)
                rules = plan_detail['BackupPlan']['Rules']  # Estrae le regole di backup

                # Verifica se almeno una regola ha una retention configurata (campo Lifecycle presente)
                retention_configured = any('Lifecycle' in rule for rule in rules)

                # Verifica se esistono CopyActions (Cross-Region o Cross-Account)
                copy_configured = False
                copy_details = []
                for rule in rules:
                    copy_actions = rule.get("CopyActions", [])
                    if copy_actions:
                        copy_configured = True
                        for action in copy_actions:
                            copy_details.append({
                                "DestinationRegion": action.get("DestinationRegion"),
                                "DestinationBackupVaultArn": action.get("DestinationBackupVaultArn")
                            })

                # Aggiunge le informazioni raccolte per questo piano all'elenco dei risultati
                results.append({
                    "PlanId": plan_id,
                    "PlanName": plan_name,
                    "CreationDate": creation_date.isoformat() if creation_date else None,
                    "RetentionPolicyPresent": retention_configured,
                    "CopyConfigured": copy_configured,       # Indica se la segregazione è attiva
                    "CopyDetails": copy_details              # Dettagli delle copie configurate (se presenti)
                })

            # Se non esiste nessun piano attivo, solleva errore (fallimento della verifica)
            assert results, "Nessun backup plan attivo trovato"

            # Salviamo il risultato parziale 
            self.partial_results["BackupPlans"] = {
                "integer_result": result.INTEGER_RESULT_TRUE,
                "pretty_result": "Backup plan analizzato con successo",
                "raw": {
                    "esito": True,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "dettaglio": results
                }
            }
            return True

        except Exception as e:
            # In caso di errore (es. nessun piano presente, permessi mancanti, API error)
            error_msg = str(e)

            # Salviamo l'errore come risultato parziale e segniamo il test come fallito
            self.partial_results["BackupPlans"] = {
                "integer_result": result.INTEGER_RESULT_INPUT_ERROR,
                "pretty_result": "Errore durante la verifica dei backup plans",
                "raw": {
                    "Details": error_msg
                }
            }
            self.failed_tests.append("BackupPlans")

            # Rimuoviamo la scrittura su file, l’output finale sarà centralizzato
            raise AssertionError(error_msg)


    # Verifica se sono presenti job di backup completati nelle ultime x ore
    def test_backup_jobs(self, inputs=None):
        try:
            # Calcola il timestamp esatto di x ore fa in formato UTC (default: 24 ore, x valore preso in input)
            start_time = datetime.now(timezone.utc) - timedelta(hours=self.job_time_window_hours)

            # Richiede ad AWS tutti i job creati dopo tale orario
            response = self.backup_client.list_backup_jobs(ByCreatedAfter=start_time)

            # Estrae la lista dei job trovati (può essere vuota)
            jobs = response.get('BackupJobs', [])

            # Lista dei job completati con successo
            successful_jobs = []

            # Analizza ogni job nella lista
            for job in jobs:
                if job.get('State') == 'COMPLETED':  # Solo quelli con stato "COMPLETED"
                    job_id = job.get('BackupJobId')
                    resource_arn = job.get('ResourceArn')
                    vault_name = job.get('BackupVaultName')
                    creation_date = job.get('CreationDate')
                    completion_date = job.get('CompletionDate')

                    # Aggiunge i dettagli di questo job alla lista dei risultati
                    successful_jobs.append({
                        "JobId": job_id,
                        "ResourceArn": resource_arn,
                        "VaultName": vault_name,
                        "CreationDate": creation_date.isoformat() if creation_date else None,
                        "CompletionDate": completion_date.isoformat() if completion_date else None
                    })

            # Se nessun job completato è stato trovato, la verifica fallisce
            assert successful_jobs, (
                f"Nessun job di backup completato trovato nelle ultime {self.job_time_window_hours} ore"
            )

            # Salviamo il risultato parziale 
            self.partial_results["BackupJobs"] = {
                "integer_result": result.INTEGER_RESULT_TRUE,
                "pretty_result": "Backup job completati trovati con successo",
                "raw": {
                    "esito": True,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "dettaglio": successful_jobs
                }
            }
            return True  # Segnala il completamento positivo al framework

        except Exception as e:
            # In caso di errore, salva il messaggio dettagliato
            error_msg = str(e)

            # Salviamo l'errore come risultato parziale e segniamo il test come fallito
            self.partial_results["BackupJobs"] = {
                "integer_result": result.INTEGER_RESULT_INPUT_ERROR,
                "pretty_result": "Errore durante la verifica dei backup jobs",
                "raw": {
                    "Details": error_msg
                }
            }
            self.failed_tests.append("BackupJobs")

            # Rimozione della scrittura su file, sarà centralizzata in aggregate_results()
            raise AssertionError(error_msg)

    # Verifica se il vault di backup è cifrato tramite una chiave KMS attiva
    def test_vault_encryption(self, inputs=None):
        try:
            # Nome del vault da analizzare (di default "Default")
            vault_name = self.vault_name

            # Recupera le informazioni sul vault specificato
            vault_info = self.backup_client.describe_backup_vault(
                BackupVaultName=vault_name
            )

            # Estrae l'ARN della chiave KMS associata (None = vault non cifrato)
            kms_key_arn = vault_info.get("EncryptionKeyArn")
            assert kms_key_arn is not None, f"Il vault '{vault_name}' non è cifrato: nessuna chiave KMS associata."

            # Richiede i metadati della chiave KMS per verificarne lo stato
            key_description = self.kms_client.describe_key(KeyId=kms_key_arn)
            key_info = key_description.get("KeyMetadata", {})

            # Estrae lo stato e il gestore della chiave KMS
            key_state = key_info.get("KeyState")
            key_manager = key_info.get("KeyManager")

            # Verifica che la chiave sia abilitata (Enabled)
            assert key_state == "Enabled", f"La chiave KMS associata al vault '{vault_name}' non è abilitata (stato: {key_state})."

            # Salviamo il risultato parziale 
            self.partial_results["VaultEncryption"] = {
                "integer_result": result.INTEGER_RESULT_TRUE,
                "pretty_result": "Cifratura del vault verificata con successo",
                "raw": {
                    "esito": True,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "dettaglio": {
                        "VaultName": vault_name,
                        "KMSKeyArn": kms_key_arn,
                        "KMSKeyState": key_state,
                        "KMSKeyManager": key_manager
                    }
                }
            }
            return True  # Segnala il completamento positivo al framework

        except Exception as e:
            # In caso di errore, salva il messaggio in formato stringa
            error_msg = str(e)

            # Salviamo l'errore come risultato parziale e segniamo il test come fallito
            self.partial_results["VaultEncryption"] = {
                "integer_result": result.INTEGER_RESULT_INPUT_ERROR,
                "pretty_result": "Errore durante la verifica della cifratura del vault",
                "raw": {
                    "Details": error_msg
                }
            }
            self.failed_tests.append("VaultEncryption")

            # Rimozione scrittura su file, sarà centralizzata in aggregate_results()
            raise AssertionError(error_msg)

    # Verifica se esiste almeno un recovery point disponibile per il restore
    def test_restore_capability(self, inputs=None):
        try:
            # Recupera un filtro opzionale per limitare la ricerca
            # a recovery point di un solo tipo di risorsa (es. "EC2", "EBS", ecc.)
            resource_filter = getattr(self, "restore_resource_type_filter", None)

            # Effettua una chiamata al client AWS Backup per ottenere tutti i recovery point
            # presenti nel vault specificato (default: 'Default' oppure quello passato da input)
            response = self.backup_client.list_recovery_points_by_backup_vault(
                BackupVaultName=self.vault_name
            )

            # Estrae la lista dei recovery point (backup completati) dalla risposta
            recovery_points = response.get("RecoveryPoints", [])

            # Lista che conterrà solo i recovery point validi per il restore
            valid_points = []

            # Cicla tutti i recovery point trovati
            for rp in recovery_points:
                # Se è specificato un filtro, salta i recovery point che non corrispondono
                if resource_filter and rp.get("ResourceType") != resource_filter:
                    continue

                # Se il backup è COMPLETED e ha una risorsa associata, lo consideriamo valido
                if rp.get("Status") == "COMPLETED" and rp.get("ResourceArn"):
                    valid_points.append({
                        "RecoveryPointArn": rp.get("RecoveryPointArn"),        # ID univoco del recovery point
                        "ResourceType": rp.get("ResourceType"),                # Tipo risorsa (es. EC2, EBS, DynamoDB, ecc.)
                        "ResourceArn": rp.get("ResourceArn"),                  # ARN della risorsa backuppata
                        "CreationDate": rp.get("CreationDate").isoformat() if rp.get("CreationDate") else None,
                        "Status": rp.get("Status")                             # Stato del recovery point (dovrebbe essere COMPLETED)
                    })

            # Se non abbiamo trovato alcun recovery point valido, fallisce il test
            assert valid_points, f"Nessun recovery point ripristinabile trovato nel vault '{self.vault_name}'" + (
                f" per la risorsa '{resource_filter}'." if resource_filter else ".")

            # Salva il risultato parziale con chiave "RestoreCapability" (verrà aggregato dopo)
            self.partial_results["RestoreCapability"] = {
                "integer_result": result.INTEGER_RESULT_TRUE,
                "pretty_result": "Recovery point per restore disponibili",
                "raw": {
                    "esito": True,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "dettaglio": valid_points
                }
            }
            # Segnala al framework Moon Cloud che il test è andato a buon fine
            return True

        except Exception as e:
            # In caso di errore qualsiasi (es. permessi, vault vuoto, ecc.) salva il messaggio
            error_msg = str(e)

            # Crea l’output in caso di fallimento
            self.partial_results["RestoreCapability"] = {
                "integer_result": result.INTEGER_RESULT_INPUT_ERROR,
                "pretty_result": "Errore durante la verifica della capacità di restore",
                "raw": {
                    "Details": error_msg  # Include il messaggio d’errore
                }
            }
            # Solleva un errore controllato per gestirlo nella catena atoms()
            self.failed_tests.append("RestoreCapability")
            raise AssertionError(error_msg)


    def aggregate_results(self, inputs=None):
        # Determina se tutti i test sono andati a buon fine
        all_passed = not self.failed_tests
        integer_result_summary = (
            result.INTEGER_RESULT_TRUE if all_passed else result.INTEGER_RESULT_FALSE
        )
        pretty_result_summary = (
            "Tutti i controlli superati"
            if all_passed
            else f"Controlli falliti: {', '.join(self.failed_tests)}"
        )

        # Prepara l'oggetto raw con i risultati parziali aggregati
        raw_data = {}

        for test_name, test_result in self.partial_results.items():
            # Ogni risultato individuale (BackupPlans, BackupJobs, VaultEncryption)
            raw_data[test_name] = {
                "integer_result": test_result["integer_result"],
                "pretty_result": test_result["pretty_result"],
                "dettagli": test_result["raw"]  # mettiamo qui solo i dati "raw" effettivi
            }

        # Se presente, aggiungi anche l’auth_mode nei metadati
        if self.auth_mode:
            raw_data["auth_mode"] = {
                "descrizione": f"Credenziali AWS fornite tramite modalità: {self.auth_mode}"
            }

        # Se il debug è abilitato, aggiungi messaggi extra
        if self.enable_debug:
            raw_data["debug"] = {
                "timestamp_esecuzione": datetime.now(timezone.utc).isoformat(),
                "parametri_usati": {
                    "vault_name": self.vault_name,
                    "job_time_window_hours": self.job_time_window_hours,
                    "restore_resource_type_filter": getattr(self, "restore_resource_type_filter", None)     
                }
            }

        # Crea l'oggetto finale Result compatibile con Moon Cloud
        self.result = result.Result(
            integer_result=integer_result_summary,
            pretty_result=pretty_result_summary,
            base_extra_data={
                "raw": raw_data,
                "refined": {
                    "cve": []   # Lista vuota per eventuali CVE (Common Vulnerabilities and Exposures) da segnalare
                }
            }
        )

        return True

    def atoms(self) -> typing.Sequence[atom.AtomPairWithException]:
        return [
            # Stato iniziale: parsing dell’input e inizializzazione dei parametri
            atom.AtomPairWithException(
                forward=self.parse_input,  # Esegue la funzione parse_input()
                forward_captured_exceptions=[
                    atom.PunctualExceptionInformationForward(
                        exception_class=AssertionError,  # Se l'input è malformato o mancante
                        action=atom.OnExceptionActionForward.STOP  # Interrompe l'esecuzione in caso di errore
                    )
                ]
            ),

            # Primo test: verifica presenza di piani di backup
            atom.AtomPairWithException(
                forward=self.test_backup_plans,  # Esegue la funzione test_backup_plans()
                forward_captured_exceptions=[
                    atom.PunctualExceptionInformationForward(
                        exception_class=AssertionError,  # Se viene sollevata un'AssertionError
                        action=atom.OnExceptionActionForward.GO_ON,  # NON interrompe la probe, ma passa allo stato successivo, ovvero alla funzione successiva
                        # Non specifichiamo result_producer perché abbiamo già salvato tutto in self.partial_results
                    )
                ]
            ),

            # Secondo test: verifica presenza di job completati nelle ultime 24 ore
            atom.AtomPairWithException(
                forward=self.test_backup_jobs,  # Esegue la funzione test_backup_jobs()
                forward_captured_exceptions=[
                    atom.PunctualExceptionInformationForward(
                        exception_class=AssertionError,  # In caso di errore logico/tecnico
                        action=atom.OnExceptionActionForward.GO_ON  # Prosegue comunque con lo stato successivo
                    )
                ]
            ),

            # Terzo test: verifica se il vault è cifrato con una KMS key attiva
            atom.AtomPairWithException(
                forward=self.test_vault_encryption,  # Esegue la funzione test_vault_encryption()
                forward_captured_exceptions=[
                    atom.PunctualExceptionInformationForward(
                        exception_class=AssertionError,  # Cattura l'errore se la KMS è assente o disabilitata
                        action=atom.OnExceptionActionForward.GO_ON  # Anche in questo caso, continua
                    )
                ]
            ),

            # Quarto test: verifica se esistono recovery point validi per il restore
            atom.AtomPairWithException(
                forward=self.test_restore_capability,  
                forward_captured_exceptions=[
                    atom.PunctualExceptionInformationForward(
                        exception_class=AssertionError,  # Gestisce fallimento (es. nessun recovery point disponibile)
                        action=atom.OnExceptionActionForward.GO_ON
                    )
                ]
            ),

            # Ultimo stato: aggregazione dei risultati parziali in un unico output finale
            atom.AtomPairWithException(
                forward=self.aggregate_results  # Questa funzione non può fallire: scrive tutto ciò che è stato raccolto 
                # Nessun blocco di gestione errori necessario qui perché aggregate_results() è sempre l’ultima fase
            )
        ]

if __name__ == "__main__":
    entrypoint.start_execution(Probe)




        