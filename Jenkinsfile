pipeline {
    agent any

    options {
        disableConcurrentBuilds()
    }

    stages {
        stage('Environment') {
            steps {
                sh '''
                    echo "===== CI ENVIRONMENT ====="
                    node --version
                    npm --version
                    python3 --version
                    git --version
                '''
            }
        }

        stage('Frontend Dependencies') {
            steps {
                sh 'npm ci'
            }
        }

        stage('Frontend Check') {
            steps {
                sh 'npm run check'
            }
        }

        stage('Backend Setup') {
            steps {
                sh '''
                    python3 -m venv .jenkins-venv
                    .jenkins-venv/bin/python -m pip install --upgrade pip
                    .jenkins-venv/bin/pip install -e "./apps/api[dev]"
                '''
            }
        }

        stage('Python Ruff') {
            steps {
                sh '.jenkins-venv/bin/ruff check --no-cache apps/api apps/agent scripts/tests scripts/run_tests.py'
            }
        }

        stage('Python Fixture Tests') {
            steps {
                sh '.jenkins-venv/bin/python -B scripts/run_tests.py'
            }
        }

        stage('Build Test Frontend') {
            environment {
                VITE_API_BASE_URL = 'http://172.16.50.93/api/v1'
            }
            steps {
                sh '''
                    echo "===== BUILD TEST FRONTEND ====="
                    echo "Target API: ${VITE_API_BASE_URL}"
                    npm run build
                '''
            }
        }

        stage('Package Test Release') {
            steps {
                sh '''
                    set -eu

                    COMMIT_SHA="$(git rev-parse --short=12 HEAD)"
                    PACKAGE="lingaasys360-${COMMIT_SHA}.tar.gz"

                    echo "===== PACKAGE TEST RELEASE ====="
                    echo "Commit: ${COMMIT_SHA}"

                    rm -rf .release
                    mkdir -p .release/apps/api
                    mkdir -p .release/apps/web

                    cp -a apps/api/app .release/apps/api/
                    cp -a apps/api/migrations .release/apps/api/
                    cp apps/api/alembic.ini .release/apps/api/
                    cp apps/api/pyproject.toml .release/apps/api/

                    cp -a apps/web/dist .release/apps/web/

                    find .release -type d -name '__pycache__' -prune -exec rm -rf {} +
                    find .release -type f -name '*.pyc' -delete

                    tar -C .release -czf "${PACKAGE}" .

                    echo "Package: ${PACKAGE}"
                    tar -tzf "${PACKAGE}"
                '''
            }
        }

        stage('Transfer Test Release') {
            steps {
                sh '''
                    set -eu

                    COMMIT_SHA="$(git rev-parse --short=12 HEAD)"
                    PACKAGE="lingaasys360-${COMMIT_SHA}.tar.gz"
                    REMOTE="/opt/lingaasys360/releases/${PACKAGE}"
                    KEY="/var/lib/jenkins/.ssh/lingaasys360_test_deploy"

                    echo "===== TRANSFER TEST RELEASE ====="
                    echo "Package: ${PACKAGE}"
                    echo "Target: 172.16.50.93"

                    test -f "${PACKAGE}"

                    scp                       -i "${KEY}"                       -o BatchMode=yes                       -o StrictHostKeyChecking=yes                       "${PACKAGE}"                       "administrator@172.16.50.93:${REMOTE}"

                    ssh                       -i "${KEY}"                       -o BatchMode=yes                       -o StrictHostKeyChecking=yes                       administrator@172.16.50.93                       "test -s '${REMOTE}' && ls -lh '${REMOTE}'"

                    echo "Transfer verified successfully."
                '''
            }
        }
    }

    post {
        success {
            echo 'LingaaSys360 CI checks passed.'
        }

        failure {
            echo 'LingaaSys360 CI failed. Review the failed stage.'
        }

        always {
            deleteDir()
        }
    }
}
