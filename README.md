# ACN Cloud Compliance Tools

Bachelor's thesis and university internship project developed at the SESAR Lab of the University of Milan.

The project focused on supporting the compliance process defined by the Italian National Cybersecurity Agency (ACN) for cloud service providers serving the Public Administration.

The work combined regulatory analysis with technical automation. A guided self-assessment checklist was developed by reorganizing the official ACN operational models, reducing ambiguity in the evaluation process and introducing implementation guidance, priorities and scoring criteria.

Alongside the checklist, three Python-based probes were developed to automatically collect technical evidence from Amazon Web Services (AWS) environments. The probes use the AWS SDK for Python (boto3), operate in read-only mode and produce structured results designed for integration with the MoonCloud platform.

## Developed probes

### AWS Backup Probe

Checks key aspects of the AWS backup strategy, including active backup plans, recently completed backup jobs, KMS encryption of backup vaults and the availability of recovery points.

The source code of this probe is included in this repository as a representative implementation of the automated verification approach developed during the project.

### CloudTrail Audit Probe

Evaluates the configuration of AWS CloudTrail, including active trails, event selectors, log storage and encryption, retention settings and the availability of recent audit events.

### IAM Privilege Audit Probe

Analyzes privileged identities and policies in AWS IAM, checking users, groups and roles with elevated permissions, MFA adoption, security conditions, approval metadata and privileged activity recorded through CloudTrail.

## Technologies and tools

- Python
- AWS
- boto3
- AWS Backup
- AWS CloudTrail
- AWS IAM
- Amazon S3
- AWS KMS
- Docker
- JSON
- Git / GitLab CI/CD
- MoonCloud

## Repository contents

This repository contains:

- the final Bachelor's thesis;
- a short thesis summary;
- the final thesis presentation;
- the complete implementation and documentation of the AWS Backup probe.

The source code of the CloudTrail Audit and IAM Privilege Audit probes is not included in this public repository. Their architecture, objectives, verification logic and results are documented in the thesis and presentation.

## Project approach

The automated probes were designed as non-invasive auditing tools. They query AWS services through read-only APIs and generate technical evidence without modifying cloud resources or performing remediation actions.

Their outputs follow a common structured format intended to make compliance checks repeatable, comparable and reusable during both self-assessment and technical auditing activities.

## Academic context

The project was developed during a university internship at the SESAR Lab (Secure and Safe Software and Systems Laboratory) of the University of Milan and formed the basis of the Bachelor's thesis:

**“Support Tools for ACN Compliance of Cloud Providers for the Italian Public Administration”**

Bachelor's degree in Security of Computer Systems and Networks  
University of Milan – Academic Year 2024/2025