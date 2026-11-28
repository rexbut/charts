{{/*
Expand the name of the chart.
*/}}
{{- define "pipecat.name" -}}
{{- default .Chart.Name .Values.nameOverride | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Create a default fully qualified app name.
We truncate at 63 chars because some Kubernetes name fields are limited to this (by the DNS naming spec).
If release name contains chart name it will be used as a full name.
*/}}
{{- define "pipecat.fullname" -}}
{{- if .Values.fullnameOverride }}
{{- .Values.fullnameOverride | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- $name := default .Chart.Name .Values.nameOverride }}
{{- if contains $name .Release.Name }}
{{- .Release.Name | trunc 63 | trimSuffix "-" }}
{{- else }}
{{- printf "%s-%s" .Release.Name $name | trunc 63 | trimSuffix "-" }}
{{- end }}
{{- end }}
{{- end }}

{{/*
Create chart name and version as used by the chart label.
*/}}
{{- define "pipecat.chart" -}}
{{- printf "%s-%s" .Chart.Name .Chart.Version | replace "+" "_" | trunc 63 | trimSuffix "-" }}
{{- end }}

{{/*
Common labels
*/}}
{{- define "pipecat.labels" -}}
helm.sh/chart: {{ include "pipecat.chart" . }}
{{ include "pipecat.selectorLabels" . }}
{{- if .Chart.AppVersion }}
app.kubernetes.io/version: {{ .Chart.AppVersion | quote }}
{{- end }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
{{- end }}

{{/*
Selector labels
*/}}
{{- define "pipecat.selectorLabels" -}}
app.kubernetes.io/name: {{ include "pipecat.name" . }}
app.kubernetes.io/instance: {{ .Release.Name }}
{{- end }}

{{/*
Create the name of the service account to use
*/}}
{{- define "pipecat.serviceAccountName" -}}
{{- if .Values.serviceAccount.create }}
{{- default (include "pipecat.fullname" .) .Values.serviceAccount.name }}
{{- else }}
{{- default "default" .Values.serviceAccount.name }}
{{- end }}
{{- end }}

{{/*
Name of the Secret holding the API keys
*/}}
{{- define "pipecat.secretName" -}}
{{- .Values.pipecat.existingSecret | default (include "pipecat.fullname" .) }}
{{- end }}

{{/*
Validate the values and fail early with a clear message
*/}}
{{- define "pipecat.validate" -}}
{{- if not .Values.pipecat.existingSecret }}
{{- $_ := required "pipecat.anthropic.apiKey is required (or set pipecat.existingSecret)" .Values.pipecat.anthropic.apiKey }}
{{- $_ := required "pipecat.google.apiKey is required (or set pipecat.existingSecret)" .Values.pipecat.google.apiKey }}
{{- if .Values.pipecat.homeAssistant.mcpUrl }}
{{- $_ := required "pipecat.homeAssistant.token is required when pipecat.homeAssistant.mcpUrl is set (or set pipecat.existingSecret)" .Values.pipecat.homeAssistant.token }}
{{- end }}
{{- end }}
{{- if not (has .Values.pipecat.tts.provider (list "phonon" "gemini")) }}
{{- fail (printf "pipecat.tts.provider must be phonon or gemini (got %q)" .Values.pipecat.tts.provider) }}
{{- end }}
{{- if not (has .Values.pipecat.stt.provider (list "parakeet" "gemini")) }}
{{- fail (printf "pipecat.stt.provider must be parakeet or gemini (got %q)" .Values.pipecat.stt.provider) }}
{{- end }}
{{- if and .Values.runner.esp32 (not .Values.hostNetwork) }}
{{- fail "runner.esp32 requires hostNetwork: true (the ESP32 SDP munging keeps only the node IP)" }}
{{- end }}
{{- if gt (int .Values.replicaCount) 1 }}
{{- fail "replicaCount must be 1: the pod binds the runner port on its node and the memory volume is ReadWriteOnce" }}
{{- end }}
{{- end }}
