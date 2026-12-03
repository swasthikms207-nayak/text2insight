import React, { useState, useEffect, useRef } from 'react';
import Navbar from './components/Navbar';
import DatasetModal from './components/DatasetModal';
import QuerySection from './components/QuerySection';
import InsightCard from './components/InsightCard';
import ChartView from './components/ChartView';
import DataTable from './components/DataTable';
import CodeInspector from './components/CodeInspector';
import ImportSwitchPage from './components/ImportSwitchPage';
import { validatePromptRules } from './utils/promptValidator';
import {
  Sparkles, Database, AlertCircle, History, RotateCcw,
  BarChart3, Table as TableIcon, Code2, ShieldAlert, FileDown
} from 'lucide-react';

export default function App() {
  // Navigation View: 'import' (1st page) or 'workspace' (analytics dashboard)
  const [activeView, setActiveView] = useState('import');

  // Application State
  const [currentDataset, setCurrentDataset] = useState(null);
  const [datasetsList, setDatasetsList] = useState([]);
  const [question, setQuestion] = useState('');
  const [mode, setMode] = useState('auto'); // 'auto', 'sql', 'pandas'
  const [loading, setLoading] = useState(false);
  const [downloadingPdf, setDownloadingPdf] = useState(false);
  const [queryResult, setQueryResult] = useState(null);
  const [queryError, setQueryError] = useState(null);
  const [history, setHistory] = useState([]);
  const resultsRef = useRef(null);

  // Modals
  const [isDatasetModalOpen, setIsDatasetModalOpen] = useState(false);

  // API Key & Provider Settings
  const [apiKeyConfig, setApiKeyConfig] = useState(() => {
    try {
      const saved = localStorage.getItem('text2insight_llm_config') || localStorage.getItem('queryblue_llm_config');
      if (saved) {
        const parsed = JSON.parse(saved);
        if (parsed.provider === 'smart-local' || parsed.provider === 'qwen') {
          parsed.provider = 'groq';
        }
        parsed.hasKey = true;
        return parsed;
      }
    } catch (e) {
      // Ignore
    }
    return {
      provider: 'groq',
      apiKey: '',
      baseUrl: 'http://localhost:11434/v1',
      modelName: 'openai/gpt-oss-120b',
      hasKey: true
    };
  });

  // Initial Data Fetch
  useEffect(() => {
    fetchInitialData();
  }, []);

  const refreshDatasetsList = async () => {
    try {
      const listRes = await fetch('/api/datasets/all');
      if (listRes.ok) {
        const listData = await listRes.json();
        setDatasetsList(Array.isArray(listData) ? listData : []);
      }
    } catch (err) {
      console.error('Failed to refresh datasets list:', err);
    }
  };

  const fetchInitialData = async () => {
    try {
      // Check current active dataset if one exists in backend
      const curRes = await fetch('/api/datasets/current');
      if (curRes.ok) {
        const curData = await curRes.json();
        if (curData && curData.id) {
          setCurrentDataset(curData);
        } else {
          setCurrentDataset(null);
        }
      }
      await refreshDatasetsList();
    } catch (err) {
      console.error('Failed to load initial dataset metadata:', err);
    }
  };

  // Execute Natural Language Query
  const executeNaturalQuery = async (
    qText,
    datasetId = currentDataset?.id,
    targetMode = mode,
    llmConfig = apiKeyConfig
  ) => {
    if (!datasetId || !qText.trim()) return;

    // Rule Check BEFORE running any prompt: validate client-side first for instant feedback
    const ruleCheck = validatePromptRules(qText, currentDataset);
    if (!ruleCheck.isValid) {
      setQueryError(ruleCheck.message);
      setQueryResult(null);
      setLoading(false);
      return;
    }

    setLoading(true);
    setQueryError(null);

    try {
      const payload = {
        dataset_id: datasetId,
        question: qText.trim(),
        mode: targetMode,
        provider: llmConfig.provider || 'groq',
        api_key: llmConfig.apiKey || null,
        model_name: llmConfig.modelName || null,
        base_url: llmConfig.baseUrl || null
      };

      const res = await fetch('/api/query/execute', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      const data = await res.json();

      if (!res.ok) {
        throw new Error(data.detail || 'Execution failed on server.');
      }

      if (!data.success) {
        setQueryError(data.error || data.safety?.message || 'Query execution failed.');
        setQueryResult(null);
      } else {
        setQueryResult(data);
        // Add to history if unique
        setHistory((prev) => {
          const filtered = prev.filter((h) => h.question !== qText);
          return [{ question: qText, timestamp: new Date().toLocaleTimeString(), codeType: data.code_type }, ...filtered].slice(0, 8);
        });
      }
    } catch (err) {
      setQueryError(err.message || 'An unexpected error occurred while processing your query.');
      setQueryResult(null);
    } finally {
      setLoading(false);
    }
  };

  // Run Custom Code
  const handleRunCustomCode = async (codeText, codeType) => {
    if (!currentDataset) return;
    setLoading(true);
    setQueryError(null);

    try {
      const payload = {
        dataset_id: currentDataset.id,
        code: codeText,
        code_type: codeType,
        original_question: question
      };

      const res = await fetch('/api/query/run-custom', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to execute custom code');

      if (!data.success) {
        setQueryError(data.error || 'Custom code execution failed.');
      }
      setQueryResult(data);
    } catch (err) {
      setQueryError(err.message || 'Custom code error');
    } finally {
      setLoading(false);
    }
  };

  // Upload Single or Multiple Files (stays on Import page so user can inspect or upload more)
  const handleUploadFile = async (fileOrFiles) => {
    const files = Array.isArray(fileOrFiles)
      ? fileOrFiles
      : fileOrFiles instanceof FileList
      ? Array.from(fileOrFiles)
      : fileOrFiles
      ? [fileOrFiles]
      : [];
    if (files.length === 0) return;

    setLoading(true);
    setQueryError(null);
    try {
      const formData = new FormData();
      const mergeParam = currentDataset ? '?merge=true' : '';
      let endpoint = `/api/datasets/upload${mergeParam}`;
      if (files.length > 1) {
        endpoint = `/api/datasets/upload-multiple${mergeParam}`;
        files.forEach((f) => formData.append('files', f));
      } else {
        formData.append('file', files[0]);
      }

      const res = await fetch(endpoint, {
        method: 'POST',
        body: formData
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to upload file(s)');

      setCurrentDataset(data.dataset);
      await refreshDatasetsList();
      setIsDatasetModalOpen(false);
      setQueryResult(null);
      setQuestion('');
    } catch (err) {
      setQueryError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  };

  // Remove a dataset from the combined workspace
  const handleDeleteDataset = async (datasetId) => {
    if (!datasetId) return;
    try {
      const res = await fetch(`/api/datasets/${datasetId}`, { method: 'DELETE' });
      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Failed to remove dataset');
      setCurrentDataset(data.active_dataset || null);
      setQueryResult(null);
      setQuestion('');
      await refreshDatasetsList();
    } catch (err) {
      setQueryError(err.message);
    }
  };

  // Connect PostgreSQL (Transitions to workspace with empty insights until user asks)
  const handleConnectPostgres = async (pgConfig) => {
    setLoading(true);
    setQueryError(null);
    try {
      const res = await fetch('/api/datasets/connect-postgres', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(pgConfig)
      });

      const data = await res.json();
      if (!res.ok) throw new Error(data.detail || 'Connection failed');

      setCurrentDataset(data.dataset);
      setIsDatasetModalOpen(false);
      setQueryResult(null);
      setQuestion('');
      setActiveView('workspace');
    } catch (err) {
      setQueryError(err.message);
      throw err;
    } finally {
      setLoading(false);
    }
  };

  // Continue to workspace with current dataset
  const handleContinueToWorkspace = () => {
    if (!currentDataset) return;
    setActiveView('workspace');
  };

  // Capture Recharts SVG as JPEG data URL for PDF embedding
  const captureChartAsJpeg = async () => {
    const svgEl = resultsRef.current?.querySelector('.recharts-wrapper svg');
    if (!svgEl) return null;
    try {
      const rect = svgEl.getBoundingClientRect();
      const width = Math.max(Math.round(rect.width), 600);
      const height = Math.max(Math.round(rect.height), 320);
      const cloned = svgEl.cloneNode(true);
      cloned.setAttribute('xmlns', 'http://www.w3.org/2000/svg');
      cloned.setAttribute('width', String(width));
      cloned.setAttribute('height', String(height));
      const svgStr = new XMLSerializer().serializeToString(cloned);
      const svgBlob = new Blob([svgStr], { type: 'image/svg+xml;charset=utf-8' });
      const svgUrl = URL.createObjectURL(svgBlob);

      return await new Promise((resolve) => {
        const img = new Image();
        img.onload = () => {
          const scale = 2;
          const canvas = document.createElement('canvas');
          canvas.width = width * scale;
          canvas.height = height * scale;
          const ctx = canvas.getContext('2d');
          ctx.fillStyle = '#ffffff';
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          ctx.scale(scale, scale);
          ctx.drawImage(img, 0, 0, width, height);
          URL.revokeObjectURL(svgUrl);
          resolve({
            dataUrl: canvas.toDataURL('image/jpeg', 0.92),
            width: canvas.width,
            height: canvas.height
          });
        };
        img.onerror = () => {
          URL.revokeObjectURL(svgUrl);
          resolve(null);
        };
        img.src = svgUrl;
      });
    } catch {
      return null;
    }
  };

  // Download Analysis Report as PDF immediately
  const handleDownloadPdf = async () => {
    if (!queryResult || downloadingPdf) return;
    setDownloadingPdf(true);
    try {
      const resolvedChartType = queryResult.chart_type || queryResult.chart?.chart_type || 'none';
      const chartCapture = resolvedChartType !== 'none' ? await captureChartAsJpeg() : null;
      const payload = {
        dataset_name: currentDataset?.name || '',
        row_count: currentDataset?.row_count ?? null,
        question: queryResult.question || question || '',
        insight: queryResult.insight || null,
        columns: queryResult.columns || [],
        rows: queryResult.rows || [],
        total_rows: queryResult.total_rows ?? null,
        code: queryResult.code || '',
        code_type: queryResult.code_type || '',
        chart_type: resolvedChartType,
        chart_image: chartCapture?.dataUrl || null,
        chart_width: chartCapture?.width || 0,
        chart_height: chartCapture?.height || 0
      };

      const res = await fetch('/api/query/export-pdf', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload)
      });
      if (!res.ok) {
        throw new Error('Failed to generate PDF report.');
      }

      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.download = `text2insight_report_${Date.now()}.pdf`;
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      URL.revokeObjectURL(url);
    } catch (err) {
      setQueryError(err.message || 'Failed to download PDF report.');
    } finally {
      setDownloadingPdf(false);
    }
  };

  // Generate dynamic suggested questions based on uploaded dataset columns
  const activeSuggested = currentDataset?.columns && currentDataset.columns.length > 0
    ? [
        `Summarize the dataset and count total records`,
        currentDataset.columns[1] ? `Top 10 records by ${currentDataset.columns[1].name}` : `Show top 10 rows`,
        currentDataset.columns[0] ? `Group by ${currentDataset.columns[0].name} and summarize` : `Compare key metrics`
      ]
    : undefined;

  return (
    <div className="min-h-screen bg-[#F8FAFD] flex flex-col text-[#1E293B]">
      
      {/* Top Navbar */}
      <Navbar
        currentDataset={currentDataset}
        activeView={activeView}
        onOpenImport={() => setActiveView('import')}
        onOpenWorkspace={() => setActiveView('workspace')}
        loading={loading}
      />

      {/* Main Container */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 space-y-6">

        {/* 1ST PAGE: IMPORT / SWITCH DATASET VIEW */}
        {activeView === 'import' ? (
          <ImportSwitchPage
            currentDataset={currentDataset}
            datasetsList={datasetsList}
            onUploadFile={handleUploadFile}
            onConnectPostgres={handleConnectPostgres}
            onContinueToWorkspace={handleContinueToWorkspace}
            onDeleteDataset={handleDeleteDataset}
            loading={loading}
          />
        ) : (
          /* "THE REST": NATURAL LANGUAGE ANALYTICS WORKSPACE */
          <div className="space-y-6 animate-in fade-in duration-300">
            
            {/* Natural Language Prompt & Input Section */}
            <div className="no-print">
              <QuerySection
                question={question}
                setQuestion={setQuestion}
                mode={mode}
                setMode={setMode}
                onSubmit={(q) => executeNaturalQuery(q)}
                loading={loading}
                suggestedQuestions={activeSuggested}
                currentDataset={currentDataset}
              />
            </div>

            {/* Prompt Rule Validation / Error Banner */}
            {queryError && (
              <div className="p-4 bg-amber-50 border border-amber-200 rounded-2xl text-xs text-amber-900 flex items-start gap-3 shadow-2xs animate-in fade-in duration-200">
                <ShieldAlert className="w-5 h-5 text-amber-600 shrink-0 mt-0.5" />
                <div className="space-y-1">
                  <p className="font-bold text-amber-950 flex items-center gap-1.5">
                    <span>Prompt Rule Validation Notice</span>
                  </p>
                  <p className="leading-relaxed text-amber-900">{queryError}</p>
                </div>
              </div>
            )}

            {/* Empty Insights Placeholder - Kept empty until user asks */}
            {!queryResult && !loading && (
              <div className="p-10 sm:p-14 text-center rounded-2xl border border-dashed border-[#CBD5E1] bg-white space-y-3 shadow-2xs">
                <div className="w-12 h-12 rounded-2xl bg-[#E8F0FE] text-[#1A73E8] mx-auto flex items-center justify-center shadow-2xs">
                  <Sparkles className="w-6 h-6" />
                </div>
                <div className="space-y-1">
                  <h3 className="text-sm font-bold text-[#1E293B]">Insights Ready</h3>
                  <p className="text-xs text-[#5F6368] max-w-md mx-auto">
                    Type a question above or click one of the suggested prompts to generate executive insights, interactive charts, and data tables.
                  </p>
                </div>
              </div>
            )}

            {/* Results Area */}
            {queryResult && (
              <div ref={resultsRef} className="space-y-6">

                {/* Report Action Bar (Screen) */}
                <div className="no-print flex items-center justify-between gap-3 px-1">
                  <span className="text-xs font-semibold text-[#5F6368]">
                    Analysis Report
                  </span>
                  <button
                    onClick={handleDownloadPdf}
                    disabled={downloadingPdf}
                    className="flex items-center gap-1.5 px-3 py-1.5 rounded-xl bg-white border border-[#D2E3FC] hover:border-[#1A73E8] hover:bg-[#E8F0FE] disabled:opacity-60 text-[#1A73E8] text-xs font-semibold shadow-2xs transition-colors cursor-pointer"
                    title="Download full analysis report as PDF"
                  >
                    <FileDown className="w-3.5 h-3.5" />
                    <span>{downloadingPdf ? 'Generating PDF...' : 'Download PDF'}</span>
                  </button>
                </div>

                {/* Print-Only Report Header */}
                <div className="hidden print:block border-b border-[#D2E3FC] pb-3 mb-4 space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="text-base font-bold text-[#1A73E8]">Text2Insight — Analysis Report</span>
                    <span className="text-xs text-[#5F6368]">{new Date().toLocaleString()}</span>
                  </div>
                  {currentDataset && (
                    <p className="text-xs text-[#5F6368]">
                      Dataset: <span className="font-semibold text-[#1E293B]">{currentDataset.name}</span> ({currentDataset.row_count} rows)
                    </p>
                  )}
                  {question && (
                    <p className="text-xs text-[#1E293B]">
                      <span className="font-semibold">Query:</span> {question}
                    </p>
                  )}
                </div>
                
                {/* 1. SHORT INSIGHT CARD */}
                {queryResult.insight && (
                  <InsightCard
                    insight={queryResult.insight}
                    executionTimeMs={queryResult.execution_time_ms}
                  />
                )}

                {/* 2. INTERACTIVE DATA TABLE (DATASET QUERY RESULTS) */}
                {queryResult.columns && queryResult.columns.length > 0 && (
                  <DataTable
                    columns={queryResult.columns}
                    rows={queryResult.rows}
                    totalRows={queryResult.total_rows}
                    allDatasetColumns={currentDataset?.columns}
                  />
                )}

                {/* 3. CHART VISUALIZATION (only when chart_type != 'none') */}
                {(queryResult.chart_type || queryResult.chart?.chart_type) !== 'none' &&
                  queryResult.chart &&
                  queryResult.chart.data?.length > 0 && (
                    <ChartView chartSpec={queryResult.chart} />
                  )}

                {/* 4. CODE INSPECTOR & SANDBOX AUDIT */}
                {queryResult.code && (
                  <CodeInspector
                    code={queryResult.code}
                    codeType={queryResult.code_type}
                    reasoning={queryResult.reasoning}
                    safety={queryResult.safety}
                    executionTimeMs={queryResult.execution_time_ms}
                    onRunCustomCode={handleRunCustomCode}
                    loading={loading}
                  />
                )}

              </div>
            )}

          </div>
        )}

      </main>

      {/* Dataset Modal (for quick modal access if triggered) */}
      <DatasetModal
        isOpen={isDatasetModalOpen}
        onClose={() => setIsDatasetModalOpen(false)}
        currentDataset={currentDataset}
        onUploadFile={handleUploadFile}
        onConnectPostgres={handleConnectPostgres}
      />

    </div>
  );
}
