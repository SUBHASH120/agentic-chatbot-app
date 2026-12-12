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

## Automatic deployment from GitHub

1. Create the GitHub OIDC deployment role:

```powershell
aws cloudformation deploy `
  --stack-name agentic-chatbot-github-oidc `
  --template-file deployment/github-oidc.yaml `
  --region ap-south-1 `
  --capabilities CAPABILITY_NAMED_IAM
```

2. In GitHub, open **Settings → Secrets and variables → Actions** and add:

- `AWS_ROLE_TO_ASSUME`: the `RoleArn` output from the OIDC stack
- `OPENAI_API_KEY`: your new OpenAI key
- `TAVILY_API_KEY`: your new Tavily key
- `RDS_PASSWORD`: a strong database password of at least 8 characters

The password must contain only letters and numbers to avoid URL encoding issues.

3. Push to `main`:

```powershell
git add .
git commit -m "Configure AWS deployment"
git push origin main
```

GitHub Actions will build the Docker image, push it to ECR, deploy CloudFormation, and print the application URL.

The role template grants broad AdministratorAccess for initial setup. Replace it with a least-privilege deployment policy before production use.
