// Delivery pipeline (Guide §8.2): runs after merge to main (SCM polling every 2 min) and nightly.
// checkout -> test -> build + tag by commit SHA -> push -> deploy to kind -> smoke test
// nightly (timer) -> full evaluation compared with the stored baseline.
// Any failure stops the pipeline; a failed deploy or smoke test is rolled back with `kubectl rollout undo`.
pipeline {
  agent any
  options {
    timestamps()
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '30'))
    timeout(time: 60, unit: 'MINUTES')
  }
  environment {
    REGISTRY = 'localhost:5001'
    NS = 'idea-validator'
  }
  stages {
    stage('Checkout') {
      steps {
        checkout scm
        script { env.TAG = sh(returnStdout: true, script: 'git rev-parse --short=7 HEAD').trim() }
        echo "Commit ${env.TAG}"
      }
    }
    stage('Lint + unit tests') {
      steps {
        // Tests run inside a throwaway image (Python 3.12), so Jenkins itself needs no Python.
        sh 'docker build -f ci/test.Dockerfile -t idea-tests:$TAG .'
      }
    }
    stage('Build + push images') {
      when { not { triggeredBy 'TimerTrigger' } }
      steps { sh 'bash scripts/push_images.sh $TAG $REGISTRY' }
    }
    stage('Deploy to kind') {
      when { not { triggeredBy 'TimerTrigger' } }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig-kind', variable: 'KUBECONFIG')]) {
          script { env.DEPLOY_STARTED = 'true' }
          sh 'bash scripts/deploy.sh $TAG $REGISTRY'
        }
      }
    }
    stage('Smoke test') {
      when { not { triggeredBy 'TimerTrigger' } }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig-kind', variable: 'KUBECONFIG')]) {
          sh 'bash scripts/smoke_test.sh'
        }
      }
    }
    stage('Nightly evaluation') {
      when { triggeredBy 'TimerTrigger' }
      steps {
        withCredentials([file(credentialsId: 'kubeconfig-kind', variable: 'KUBECONFIG')]) {
          sh 'bash scripts/check_eval.sh'
          sh 'bash scripts/check_verdict_eval.sh'
        }
      }
    }
  }
  post {
    failure {
      script {
        if (env.DEPLOY_STARTED == 'true') {
          withCredentials([file(credentialsId: 'kubeconfig-kind', variable: 'KUBECONFIG')]) {
            sh 'bash scripts/rollback.sh'
          }
        }
      }
      echo 'Pipeline failed, nothing promoted'
    }
    success { echo "Deployed ${env.TAG}" }
    always { archiveArtifacts artifacts: 'eval/results/*.json', allowEmptyArchive: true }
  }
}
