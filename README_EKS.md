# MicroStore EKS Deployment

This folder contains Kubernetes manifests for the existing MicroStore application.

## Architecture

Browser -> AWS Application Load Balancer -> frontend-service -> Nginx -> backend Kubernetes Services -> existing PostgreSQL RDS

No domain is required. Open the ALB DNS hostname returned by:

```powershell
kubectl get ingress microstore-ingress -n microstore
```

## Folders

- `k8s/deployments/` - Deployments for frontend and four backend services
- `k8s/services/` - internal ClusterIP Services
- `k8s/ingress/` - internet-facing AWS ALB Ingress
- `k8s/hpa/` - CPU-based HPA, 2 to 6 replicas
- `k8s/config/` - namespace, ConfigMap and examples for Secret/RDS CA

## Before deploy

1. Build and push these images to ECR:
   - `microstore-user-service`
   - `microstore-product-service`
   - `microstore-order-service`
   - `microstore-payment-service`
   - `microstore-frontend`
2. Replace `REPLACE_WITH_ECR_URI` in the Deployment files with your AWS account ECR registry, or have GitHub Actions patch the images during deployment.
3. Create the real application Secret. Do not commit the password or JWT secret.
4. Create the RDS CA ConfigMap:

```powershell
kubectl create namespace microstore
kubectl create configmap rds-ca -n microstore --from-file=global-bundle.pem=./global-bundle.pem
kubectl create secret generic microstore-secrets -n microstore `
  --from-literal=DATABASE_URL='postgresql://postgres:PASSWORD@RDS-ENDPOINT:5432/postgres' `
  --from-literal=JWT_SECRET='LONG_RANDOM_SECRET'
```

5. Ensure the existing RDS security group permits TCP 5432 from the EKS workload/node egress source. Do not open PostgreSQL to `0.0.0.0/0`.
6. Install the AWS Load Balancer Controller in EKS before applying the Ingress.
7. Install Metrics Server before expecting HPA metrics to work.

## Deploy

```powershell
kubectl apply -k .\k8s
kubectl get pods -n microstore
kubectl get svc -n microstore
kubectl get ingress -n microstore
```

Wait for the ALB address:

```powershell
kubectl get ingress microstore-ingress -n microstore -w
```

Then open the `ADDRESS` value in a browser.

## Service-to-service communication

Use Kubernetes Service DNS names, not localhost:

- `http://user-service:8001`
- `http://product-service:8002`
- `http://order-service:8003`
- `http://payment-service:8004`

The existing frontend Nginx `/api/...` proxy design is retained.

## Autoscaling

HPA is configured for 2-6 replicas at 70% average CPU. HPA requires Metrics Server and CPU requests on the containers. HPA scales Pods; it does not automatically create more EC2 nodes. Configure Karpenter or another node autoscaling mechanism separately when you are ready.
