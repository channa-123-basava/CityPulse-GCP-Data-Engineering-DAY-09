# CityPulse – Real-Time Mobility Intelligence & BigQuery Analytics Platform

An end-to-end mobility data engineering platform designed to integrate, process, validate, secure, and analyze urban transportation data using a modular data pipeline architecture.

CityPulse brings together trip information, GPS events, payments, drivers, vehicles, service incidents, and trip events to support mobility analytics, operational monitoring, and data-driven decision-making.

---

## 1. Project Overview

CityPulse is a collaborative data engineering project developed by a five-member team.

The platform is designed to process mobility data through a structured pipeline covering:

- Cloud storage and data security.
- Streaming data ingestion.
- Data processing and warehouse transformations.
- Data analytics and quality management.
- Governance and monitoring.
- Failure recovery, cost management, and integration testing.

The target architecture uses Google Cloud Platform (GCP), with BigQuery as the analytical warehouse.

**Implementation status:** The documented data processing and warehouse workflows include a local Python and MySQL implementation. GCP services and BigQuery deployment are part of the target architecture and should not be considered deployed unless separately verified.

## 2. Project Objectives

1. Build an integrated mobility data engineering platform.
2. Organize multiple transportation datasets.
3. Design reliable data ingestion and processing workflows.
4. Support batch and streaming data processing.
5. Build analytical warehouse structures.
6. Implement data validation and quality checks.
7. Establish governance and security practices.
8. Test pipeline reliability and failure recovery.
9. Monitor processing and operational costs.
10. Provide analytics-ready data for reporting and decision-making.

## 3. Business Use Cases

| Use case | Description |
|---|---|
| Trip monitoring | Analyze trip activity and lifecycle progression. |
| GPS analytics | Process GPS events and identify data quality issues. |
| Payment monitoring | Reconcile payment records with trips. |
| Driver analytics | Analyze driver-related information. |
| Vehicle analytics | Support vehicle utilization analysis. |
| Service monitoring | Analyze operational incidents. |
| Data quality | Identify invalid, duplicate, and unmatched records. |
| Mobility reporting | Provide structured datasets for analytical reporting. |
| Pipeline monitoring | Track processing status and failures. |
| Cost management | Support cloud resource and processing cost analysis. |

## 4. Team Structure and Responsibilities

The project is divided among five members, with each member responsible for a specific engineering area.

| Member | Role | Assigned Missions | Technologies |
|---|---|---|---|
| Member 1 | Cloud Storage & Security Engineer | A and G | Cloud Storage, Python, IAM, JSON |
| Member 2 | Streaming Data Engineer | B | Pub/Sub, Dataflow, Apache Beam |
| Member 3 | BigQuery & SQL Engineer | C and D | BigQuery, SQL, MERGE |
| Member 4 | Data Analytics & Quality Engineer | E, F and Governance | SQL, Python, Monitoring |
| Member 5 | Testing & Integration Engineer | Failure Recovery, Cost and Integration | Python, Testing, GCP |

### Member 1 – Cloud Storage & Security Engineer

Responsibilities:
- Cloud storage organization.
- Data storage structure and access management.
- Security configuration.
- IAM role and permission management.
- JSON-based configuration and metadata handling.

Technologies: Cloud Storage, Python, IAM, JSON.

### Member 2 – Streaming Data Engineer

Responsibilities:
- Streaming data ingestion design.
- Event processing.
- Message-based data movement.
- Streaming pipeline development.
- Dataflow processing.

Technologies: Pub/Sub, Dataflow, Apache Beam.

### Member 3 – BigQuery & SQL Engineer

Responsibilities:
- Warehouse design.
- SQL transformations.
- Raw and refined data processing.
- GPS deduplication and invalid-record quarantine.
- Orphan payment identification and quarantine.
- Trip lifecycle reconstruction.
- Payment reconciliation.
- Analytics mart creation.

Technologies: BigQuery, SQL, MERGE.

### Member 4 – Data Analytics & Quality Engineer

Responsibilities:
- Analytical data preparation.
- Data quality validation.
- Business-level analytical queries.
- Monitoring and quality reporting.
- Governance-related activities.

Technologies: SQL, Python, Monitoring.

### Member 5 – Testing & Integration Engineer

Responsibilities:
- End-to-end integration testing.
- Failure and recovery testing.
- Pipeline reliability validation.
- Cost analysis.
- Integration of project components.

Technologies: Python, Testing, GCP.

*Note: This section records the team's assigned responsibilities. Individual completion status should be supported by each member's implementation evidence.*

## 5. Target System Architecture

The proposed architecture uses GCP services to support data ingestion, processing, storage, analytics, security, orchestration, and monitoring.

### Architecture workflow

```text
                 MOBILITY DATA SOURCES
                          |
        ---------------------------------------
        |         |          |               |
      Trips      GPS      Payments       Drivers
        |         |          |               |
        ---------------------------------------
                          |
                 Vehicles / Incidents
                     / Trip Events
                          |
                          v
                 GOOGLE CLOUD STORAGE
                     (Raw Data)
                          |
                          v
                       PUB/SUB
                  (Event Messaging)
                          |
                          v
                      DATAFLOW
                (Apache Beam Processing)
                          |
                          v
                      BIGQUERY
                          |
               ----------------------
               |                    |
            RAW LAYER          REFINED LAYER
                                    |
                                    v
                              ANALYTICS MARTS
                                    |
                                    v
                             BI / REPORTING

       IAM / CLOUD STORAGE SECURITY
       CLOUD SCHEDULER / WORKFLOWS
       CLOUD LOGGING / MONITORING
       TESTING / FAILURE RECOVERY
       COST MANAGEMENT
```

**Architecture note:** This is the planned target architecture. The local MySQL implementation is separate from an actual GCP deployment.

## 6. Dataset Description

The project uses seven synthetic mobility datasets.

| Dataset | Description | Source Records |
|---|---|---:|
| trips.csv | Trip information and trip details | 25,000 |
| gps_events.csv | GPS location and movement events | 74,908 |
| payments.csv | Trip payment transactions | 22,318 |
| drivers.csv | Driver master information | 1,200 |
| vehicles.csv | Vehicle master information | 800 |
| service_incidents.csv | Service and operational incidents | 934 |
| trip_events.csv | Trip lifecycle event records | 119,156 |
| **Total** | **All source datasets** | **244,316** |

The datasets are synthetic and are used for development, processing, validation, and analytics.

## 7. Technology Stack

| Category | Technologies |
|---|---|
| Programming | Python |
| Data manipulation | pandas |
| SQL | SQL, BigQuery SQL, MERGE |
| Cloud storage | Google Cloud Storage |
| Streaming | Pub/Sub |
| Data processing | Dataflow, Apache Beam |
| Data warehouse | BigQuery |
| Security | IAM |
| Configuration | JSON |
| Monitoring | Cloud monitoring tools |
| Testing | Python testing tools |
| Local database implementation | MySQL |
| Database connectivity | mysql-connector-python |
| Development environment | VS Code |
| Version control | Git |

The technologies listed describe the project stack and assigned responsibilities. Actual implementation and deployment status should be verified separately.

## 8. Data Warehouse Design

The project follows a three-layer warehouse approach.

### 8.1 Raw Layer

Purpose:
- Store imported source datasets.
- Preserve original records.
- Maintain source-level traceability.
- Support raw data validation.

Local implementation database: `citypulse_raw`

### 8.2 Refined Layer

Purpose:
- Store cleaned and validated records.
- Remove duplicate records from clean datasets.
- Separate invalid records into quarantine tables.
- Identify orphan records.
- Prepare structured datasets for analytics.

Local implementation database: `citypulse_refined`

### 8.3 Analytics Mart Layer

Purpose:
- Store analytics-ready datasets.
- Support business reporting.
- Provide reusable analytical structures.
- Enable mobility performance analysis.

Local implementation database: `citypulse_mart`

The local warehouse implementation includes 12 analytics marts.

## 9. Data Engineering Workflow

The overall project workflow is organized into the following stages:

1. Source dataset preparation.
2. Cloud storage and security design.
3. Batch and streaming ingestion.
4. Data processing and transformation.
5. Raw and refined warehouse creation.
6. Data quality validation.
7. Trip lifecycle reconstruction.
8. Payment reconciliation.
9. Analytics mart generation.
10. Governance and monitoring.
11. Integration and failure recovery testing.
12. Documentation and project validation.

## 10. Local Data Validation Results

The following results were recorded in the local implementation.

### Raw data validation

| Validation | Result |
|---|---:|
| Total source records | 244,316 |
| Duplicate GPS event IDs | 2 duplicated IDs |
| Excess duplicate GPS rows | 3 |
| Invalid GPS coordinate rows | 111 |
| Negative GPS speed rows | 0 |
| Orphan payment records | 100 |
| Orphan GPS records | 0 |
| Orphan trip event records | 0 |
| Negative payment amounts | 0 |

### Refined warehouse results

| Dataset / Result | Records |
|---|---:|
| Refined trips | 25,000 |
| Clean GPS events | 74,794 |
| Rejected GPS events | 111 |
| Duplicate GPS rows quarantined | 3 |
| Valid payments | 22,218 |
| Orphan payments quarantined | 100 |
| Drivers | 1,200 |
| Vehicles | 800 |
| Service incidents | 934 |
| Trip events | 119,156 |
| Trip lifecycle records | 25,000 |
| Payment reconciliation records | 22,318 |
| Analytics marts | 12 |
| Failure/recovery tests reported passed | 8 |

These figures represent the recorded local implementation results, not independently verified GCP outputs.

## 11. Data Quality and Transformation

The warehouse processing includes:

### GPS Deduplication

Duplicate GPS events are identified using SQL window functions such as `ROW_NUMBER()`.

### Invalid GPS Quarantine

Invalid coordinate records are separated into rejected-record tables for traceability.

### Orphan Payment Handling

Payment records without matching trips are identified and stored separately.

### Trip Lifecycle Reconstruction

Trip events are used to reconstruct trip lifecycle information.

### Payment Reconciliation

Payment and trip information are reconciled to create structured outputs.

### Analytics Mart Creation

Twelve analytical marts are created to support reporting and business analysis.


## 12. Testing and Validation

Testing activities cover:

- Raw dataset validation.
- Duplicate record detection.
- Invalid record identification.
- Orphan record identification.
- Refined warehouse validation.
- Trip lifecycle validation.
- Payment reconciliation.
- Analytics mart verification.
- Repeatability checks.
- Failure and recovery scenarios.
- Integration validation.

Eight failure/recovery tests were reported as passed in the local implementation evidence.

The full team should maintain separate evidence for each assigned testing and integration activity.

## 13. Security and Governance

Security and governance are important parts of the CityPulse architecture.

The project design includes:

- IAM-based access management.
- Secure storage access.
- Environment-based credential configuration.
- JSON-based configuration management.
- `.gitignore` protection.
- Secret-handling practices.
- Data validation and traceability.
- Monitoring and governance controls.

In the local implementation, database credentials were moved to environment-variable configuration, `.env.example` and `.gitignore` were added, and staged files were checked for exposed credentials.

## 14. Team Collaboration

The five-member team divides the project into specialized engineering areas:

| Member | Main Contribution Area |
|---|---|
| Member 1 | Cloud storage and security |
| Member 2 | Streaming ingestion and processing |
| Member 3 | BigQuery and SQL warehouse engineering |
| Member 4 | Analytics, data quality and governance |
| Member 5 | Testing, integration, failure recovery and cost |

Each member is responsible for documenting assigned work, implementation evidence, challenges, resolutions, and learning outcomes.

## 15. Challenges and Solutions

| Challenge | Solution / Approach |
|---|---|
| Data from multiple sources | Organized datasets into structured processing stages. |
| Duplicate GPS events | Used SQL window functions and quarantine tables. |
| Invalid coordinates | Separated rejected records from clean data. |
| Orphan payments | Identified and quarantined unmatched payment records. |
| SQL runner parsing issues | Improved handling of comments, quotes, and delimiters. |
| Repeatable transformations | Rebuilt derived datasets safely. |
| Credential exposure risk | Used environment variables and Git ignore rules. |
| Pipeline reliability | Included failure/recovery validation. |
| Team integration | Divided responsibilities into specialized engineering areas. |

## 16. Current Implementation Status

| Component | Status |
|---|---|
| Synthetic dataset import | Completed in local implementation |
| Raw data validation | Completed |
| Refined warehouse tables | Completed |
| GPS deduplication | Completed |
| Invalid GPS quarantine | Completed |
| Orphan payment quarantine | Completed |
| Trip lifecycle reconstruction | Completed |
| Payment reconciliation | Completed |
| Analytics mart creation | 12 marts created |
| Failure/recovery testing | 8 tests reported passed |
| Database credential security improvements | Completed |
| Individual contribution documentation | Generated and validated |
| Team-wide integration evidence | Verify team records |
| GCP deployment | Not deployed |
| BigQuery deployment | Not deployed |
| Pub/Sub and Dataflow deployment | Not deployed |
| Cloud monitoring deployment | Not deployed |

## 17. Future Enhancements

- Deploy the target architecture on Google Cloud Platform.
- Move raw mobility data into Google Cloud Storage.
- Implement streaming ingestion using Pub/Sub.
- Build scalable processing pipelines using Dataflow and Apache Beam.
- Deploy refined and analytics layers in BigQuery.
- Add Cloud Scheduler or Workflows for orchestration.
- Implement centralized logging and monitoring.
- Build interactive dashboards using Looker Studio or Power BI.
- Add automated data quality alerts.
- Introduce CI/CD for pipeline testing and deployment.
- Add cloud cost monitoring and optimization.

## 18. Project Limitations

- The documented warehouse implementation uses local MySQL.
- GCP services represent the planned architecture and are not deployed.
- BigQuery execution has not been established by the local MySQL results.
- Pub/Sub streaming and Dataflow processing are not part of the confirmed local implementation.
- PySpark was not used in the confirmed Member 3 workflow.
- Source datasets are synthetic.
- Cloud monitoring and dashboard deployment remain future enhancements.

## 19. Conclusion

CityPulse provides a structured approach to urban mobility data engineering through a five-member collaborative project.

The project covers cloud storage and security, streaming data engineering, warehouse transformations, analytics and governance, and testing and integration.

The local implementation demonstrates data ingestion, raw data validation, refined warehouse transformations, GPS deduplication, invalid-record quarantine, payment reconciliation, trip lifecycle reconstruction, and analytics mart generation.

The proposed GCP architecture provides a foundation for future deployment using Cloud Storage, Pub/Sub, Dataflow, BigQuery, IAM, and monitoring services.

---

## 20. Additional Documentation

Individual and technical documentation is maintained separately:

- `MEMBER3_README.md` – Member 3 technical implementation.
- `MEMBER3_ARCHITECTURE.md` – Member 3 architecture documentation.
- `MEMBER3_TECHNICAL_NOTES.md` – Technical implementation notes.
- `MEMBER3_INDIVIDUAL_CONTRIBUTION_REPORT.md` – Individual contribution report.
- `member3_final_audit_report.md` – Technical audit and verification.
- `reports/member3/MEMBER3_INDIVIDUAL_CONTRIBUTION_REPORT_DAY09.md` – Day 09 contribution report.
- `reports/member3/MEMBER3_REPORT_EVIDENCE_INDEX.md` – Evidence index.

---

**Project:** CityPulse – Real-Time Mobility Intelligence & BigQuery Analytics Platform

**Team Size:** 5 Members

**Source Datasets:** 7

**Source Records:** 244,316

**Local Warehouse:** MySQL

**Target Cloud Platform:** Google Cloud Platform

**Target Analytical Warehouse:** BigQuery

**Analytics Marts:** 12

**Failure/Recovery Tests:** 8 reported passed

**Project Approach:** Collaborative end-to-end data engineering and analytics platform.
