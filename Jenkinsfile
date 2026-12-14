// VayuSense pipeline (FR-C2, Table 12 of the SRS)
pipeline {
    agent any

    options {
        // Keep the last 20 builds, never run two builds at once, give up after 30 minutes
        buildDiscarder(logRotator(numToKeepStr: '20'))
        // Our own Checkout stage gets the code, so skip the automatic one
        skipDefaultCheckout(true)
        disableConcurrentBuilds()
        timeout(time: 30, unit: 'MINUTES')
    }

    parameters {
        // The Retrain CronJob (Phase 8) starts builds with RETRAIN=true (FR-C8)
        booleanParam(name: 'RETRAIN', defaultValue: false,
                     description: 'Run the trust gate, training and quality gate before building')
    }

    triggers {
        // Start a build when GitHub sends a push webhook (FR-C1)
        githubPush()
    }

    environment {
        // Docker Hub account the images are pushed to. The login itself comes from credentials
        REGISTRY_USER = 'kavyagupta3011'
        TAG = "${env.BUILD_NUMBER}"
        // The Jenkins service starts with a non-UTF-8 locale, and Ansible needs UTF-8
        LANG = 'C.UTF-8'
        LC_ALL = 'C.UTF-8'
    }

    stages {
        stage('Checkout') {
            steps {
                checkout scm
                sh 'git log --oneline -1'
            }
        }

        stage('Unit tests') {
            // Ruff and pytest in a clean Python container (FR-C4: a failing test stops the build).
            // The pip cache is kept in a Docker volume so later builds are faster.
            // No cache files are written into the workspace, because the container runs as root.
            steps {
                sh '''
                    docker run --rm \
                      -v "$WORKSPACE":/src -w /src \
                      -v vayusense-pip-cache:/root/.cache/pip \
                      -e PYTHONDONTWRITEBYTECODE=1 \
                      python:3.10 \
                      sh -c "pip install --quiet --timeout 120 --retries 5 -r requirements-dev.txt \
                             && ruff check --no-cache . \
                             && pytest -v -p no:cacheprovider"
                '''
            }
        }

        // Stages 3 to 5 run only when RETRAIN=true. Each one runs as a Job in the cluster,
        // where the readings and models are. A failed gate fails the build, so nothing is deployed
        stage('Trust gate') {
            when { expression { params.RETRAIN } }
            steps {
                sh 'bash k8s/run_step.sh trust-gate python ml/trust_gate.py'
            }
        }

        stage('Train') {
            when { expression { params.RETRAIN } }
            steps {
                sh 'bash k8s/run_step.sh train python ml/train.py'
            }
        }

        stage('Quality gate') {
            when { expression { params.RETRAIN } }
            steps {
                sh 'bash k8s/run_step.sh quality-gate python ml/quality_gate.py'
            }
        }

        stage('Build images') {
            // Every image gets the build number as its tag, plus latest (FR-C5)
            steps {
                sh '''
                    docker build -f sensors/Dockerfile -t $REGISTRY_USER/vayusense-sensor:$TAG -t $REGISTRY_USER/vayusense-sensor:latest .
                    docker build -f app/Dockerfile -t $REGISTRY_USER/vayusense-app:$TAG -t $REGISTRY_USER/vayusense-app:latest .
                    docker build -f ml/Dockerfile -t $REGISTRY_USER/vayusense-ml:$TAG -t $REGISTRY_USER/vayusense-ml:latest .
                '''
            }
        }

        stage('Push') {
            // The Docker Hub token is read from Vault at push time (FR-X2).
            // Jenkins only holds the AppRole login, which can read that one secret
            steps {
                withCredentials([string(credentialsId: 'vault-role-id', variable: 'VAULT_ROLE_ID'),
                                 string(credentialsId: 'vault-secret-id', variable: 'VAULT_SECRET_ID')]) {
                    dir('ansible') {
                        sh 'ansible-playbook site.yml --tags push -e image_tag=$TAG'
                    }
                }
            }
            post {
                always {
                    // The playbook logs out too; this is a safety net if it crashed
                    sh 'docker logout || true'
                }
            }
        }

        stage('Deploy') {
            // Ansible applies k8s/ with the new tag and waits for every rollout (FR-C6, FR-K5).
            // If a rollout fails, the deploy_k8s role puts the previous version back (NFR-R2)
            steps {
                // The Vault login lets Ansible refresh the retrain CronJob's Jenkins login
                withCredentials([string(credentialsId: 'vault-role-id', variable: 'VAULT_ROLE_ID'),
                                 string(credentialsId: 'vault-secret-id', variable: 'VAULT_SECRET_ID')]) {
                    dir('ansible') {
                        sh 'ansible-playbook site.yml --tags deploy -e image_tag=$TAG'
                    }
                }
            }
        }
    }

    post {
        always {
            // Remove old image tags and finished Jobs; a failed cleanup never fails the build
            dir('ansible') {
                sh 'ansible-playbook site.yml --tags cleanup || true'
            }
        }
        // Email on a failed build and on the first good build after a failure (FR-C9).
        // The address list lives in Jenkins (Default Recipients), not in the repo
        failure {
            emailext(
                to: '$DEFAULT_RECIPIENTS',
                subject: "VayuSense build #${env.BUILD_NUMBER} FAILED",
                body: "Build #${env.BUILD_NUMBER} failed (RETRAIN=${params.RETRAIN}).\n" +
                      "A failed gate or deploy leaves the last good version running.\n\n" +
                      "Console: ${env.BUILD_URL}console",
                attachLog: true, compressLog: true
            )
        }
        fixed {
            emailext(
                to: '$DEFAULT_RECIPIENTS',
                subject: "VayuSense build #${env.BUILD_NUMBER} is back to normal",
                body: "Build #${env.BUILD_NUMBER} passed after a failure.\n\n${env.BUILD_URL}"
            )
        }
        cleanup {
            // Runs last, after the emails
            deleteDir()
        }
    }
}
