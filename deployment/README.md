# AWS ECS Fargate deployment

## Architecture

- Public Application Load Balancer
- Two ECS Fargate services: Streamlit UI and FastAPI API
- Private Amazon RDS PostgreSQL 16 database with pgvector
- AWS Secrets Manager for API keys and database connection
- Amazon ECR for the application image

## Prerequisites

- AWS CLI configured with permissions for CloudFormation, ECS, ECR, RDS, EC2, ALB, IAM, Logs, and Secrets Manager
- Docker Desktop
- OpenAI API key
- Optional Tavily API key

## Deploy

From PowerShell:

```powershell
$env:OPENAI_API_KEY = "your-key"
$env:TAVILY_API_KEY = "your-key"
.\deployment\deploy.ps1
```

The script creates or updates the `agentic-chatbot` CloudFormation stack in `ap-south-1`.

To use a different region or stack name:

```powershell
.\deployment\deploy.ps1 -Region "us-east-1" -StackName "agentic-chatbot-prod"
```

Set `RDS_PASSWORD` to control the database password. Otherwise, the script generates a random password.

The deployment outputs an HTTP URL. For HTTPS and a custom domain, add a Route 53 alias and ACM certificate, then replace the HTTP listener with HTTPS.

## Update

Push a new image and update both ECS services:

```powershell
.\deployment\deploy.ps1
```

## Remove

```powershell
aws cloudformation delete-stack --stack-name agentic-chatbot --region ap-south-1
```

RDS is configured with a final snapshot. Delete the snapshot manually if it is no longer needed.
