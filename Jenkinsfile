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
                sh '.jenkins-venv/bin/ruff check apps/api'
            }
        }

        stage('Backend Tests') {
            steps {
                sh '.jenkins-venv/bin/pytest apps/api/tests'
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
