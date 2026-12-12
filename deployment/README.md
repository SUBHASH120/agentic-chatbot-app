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

The application deploys automatically whenever code is pushed to `main`.

1. Create a dedicated IAM deployment user with the permissions required for ECR, ECS, RDS, CloudFormation, EC2, ELB, Secrets Manager, Logs, and IAM.
2. In GitHub, open **Settings → Secrets and variables → Actions** and add:

- `AWS_ACCESS_KEY_ID`: deployment IAM user access key
- `AWS_SECRET_ACCESS_KEY`: deployment IAM user secret key
- `OPENAI_API_KEY`: OpenAI secret key
- `TAVILY_API_KEY`: Tavily secret key
- `RDS_PASSWORD`: a strong database password containing only letters and numbers

3. Push to `main`:

```powershell
git add .
git commit -m "Update application"
git push origin main
```

GitHub Actions will:

1. Authenticate to AWS.
2. Build the Docker image.
3. Push the image to Amazon ECR.
4. Deploy or update the CloudFormation stack.
5. Print the application URL.

Workflow: `.github/workflows/deploy.yml`

Infrastructure template: `deployment/ecs-fargate.yaml`

For production, replace broad IAM permissions with a least-privilege deployment policy and rotate AWS access keys periodically.
