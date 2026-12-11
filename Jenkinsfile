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

    environment {
        // Docker Hub account the images are pushed to. The login itself comes from credentials
        REGISTRY_USER = 'kavyagupta3011'
        TAG = "${env.BUILD_NUMBER}"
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
            // The Docker Hub token comes from Jenkins credentials, never from this file (FR-X2).
            // Single quotes, so Groovy never puts the token into the command line
            steps {
                withCredentials([usernamePassword(credentialsId: 'dockerhub-vayusense',
                                                  usernameVariable: 'DH_USER',
                                                  passwordVariable: 'DH_TOKEN')]) {
                    sh '''
                        echo "$DH_TOKEN" | docker login -u "$DH_USER" --password-stdin
                        for img in sensor app ml; do
                            docker push $REGISTRY_USER/vayusense-$img:$TAG
                            docker push $REGISTRY_USER/vayusense-$img:latest
                        done
                    '''
                }
            }
            post {
                always {
                    sh 'docker logout'
                }
            }
        }
    }

    post {
        always {
            deleteDir()
        }
    }
}
