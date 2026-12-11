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
    }

    post {
        always {
            deleteDir()
        }
    }
}
