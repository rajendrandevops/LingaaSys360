pipeline {
    agent any

    options {
        disableConcurrentBuilds()
    }

    // Validation only. No release package, credentials or transfer path exists.
    // Publication requires a separately reviewed qualified release pipeline.
    environment {
        VITE_API_BASE_URL = '/api/v1'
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
                sh 'npm ci --ignore-scripts --no-audit --no-fund'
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
