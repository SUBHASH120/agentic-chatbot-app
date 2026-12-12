param(
    [string]$Region = "ap-south-1",
    [string]$StackName = "agentic-chatbot",
    [string]$RepositoryName = "agentic-chatbot"
)

$ErrorActionPreference = "Stop"

$awsExecutable = (Get-Command aws -ErrorAction SilentlyContinue).Source
if (-not $awsExecutable) {
    $candidate = Join-Path $env:LOCALAPPDATA "Programs\Amazon\AWSCLIV2\aws.exe"
    if (Test-Path $candidate) {
        $awsExecutable = $candidate
    }
}
if (-not $awsExecutable) {
    throw "AWS CLI is required but not installed or not in PATH"
}

function Invoke-Aws {
    param([Parameter(ValueFromRemainingArguments = $true)][string[]]$Arguments)
    & $awsExecutable @Arguments
}

function Require-Command($Name) {
    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "$Name is required but not installed or not in PATH"
    }
}

Require-Command docker

$account = Invoke-Aws sts get-caller-identity --query Account --output text
if ($LASTEXITCODE -ne 0) { throw "AWS credentials are not configured" }

$openAIKey = if ($env:OPENAI_API_KEY) { $env:OPENAI_API_KEY } else { Read-Host "Enter OPENAI_API_KEY" }
$tavilyKey = if ($env:TAVILY_API_KEY) { $env:TAVILY_API_KEY } else { Read-Host "Enter TAVILY_API_KEY (leave blank if unused)" }
$dbPassword = if ($env:RDS_PASSWORD) { $env:RDS_PASSWORD } else { -join ((65..90) + (97..122) + (48..57) | Get-Random -Count 24 | ForEach-Object {[char]$_}) }

& $awsExecutable ecr describe-repositories --repository-names $RepositoryName --region $Region *> $null
if ($LASTEXITCODE -ne 0) {
    & $awsExecutable ecr create-repository --repository-name $RepositoryName --region $Region *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Unable to create or find the ECR repository '$RepositoryName'"
    }
}

$registry = "${account}.dkr.ecr.${Region}.amazonaws.com"
$imageUri = "${registry}/${RepositoryName}:latest"

Invoke-Aws ecr get-login-password --region $Region | docker login --username AWS --password-stdin $registry
if ($LASTEXITCODE -ne 0) { throw "ECR login failed" }

Set-Location (Split-Path -Parent $PSScriptRoot)
docker build -t $imageUri .
if ($LASTEXITCODE -ne 0) { throw "Docker build failed" }
docker push $imageUri
if ($LASTEXITCODE -ne 0) { throw "Docker push failed" }

$template = Join-Path $PSScriptRoot "ecs-fargate.yaml"
Invoke-Aws cloudformation deploy `
    --stack-name $StackName `
    --template-file $template `
    --region $Region `
    --capabilities CAPABILITY_IAM `
    --parameter-overrides `
        EnvironmentName=chatbot `
        ImageURI=$imageUri `
        DBPassword=$dbPassword `
        OpenAIKey=$openAIKey `
        TavilyKey=$tavilyKey

if ($LASTEXITCODE -ne 0) { throw "CloudFormation deployment failed" }

$url = Invoke-Aws cloudformation describe-stacks --stack-name $StackName --region $Region --query "Stacks[0].Outputs[?OutputKey=='ApplicationURL'].OutputValue" --output text
Write-Host "Deployment complete: $url"
