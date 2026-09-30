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

        stage('Backend Ruff') {
            steps {
                sh '''
                    echo "===== JENKINS RUFF DIAGNOSTICS ====="

                    echo "Git commit:"
                    git rev-parse HEAD

                    echo "Git status:"
                    git status --short

                    echo "Ruff version:"
                    .jenkins-venv/bin/ruff --version

                    echo "Working env.py hash:"
                    git hash-object apps/api/migrations/env.py

                    echo "Committed env.py hash:"
                    git rev-parse HEAD:apps/api/migrations/env.py

                    echo "Ruff environment:"
                    env | grep -i '^RUFF' || echo "No RUFF environment variables"

                    echo "Ruff project settings:"
                    .jenkins-venv/bin/ruff check apps/api/migrations/env.py --show-settings | grep -E 'project_root|config|src|extend|exclude' | head -40

                    echo "===== ACTUAL RUFF CHECK ====="
                    .jenkins-venv/bin/ruff check apps/api
                '''
            }
        }

        stage('Backend Tests') {
            steps {
                sh '.jenkins-venv/bin/pytest apps/api/tests'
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
