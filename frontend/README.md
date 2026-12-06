# Frontend (Angular)

Dashboard for the document intelligence API: overview metrics and upload, document list,
document view (page image or text beside extracted fields, evidence, confidence and
inline review), review queue, and batches with exports.

```bash
npm install
npm start          # http://localhost:4200, proxies /api to http://localhost:8000
npm run build      # production bundle in dist/frontend/browser
```

Set your name in the top bar before reviewing; it is recorded on every review action.
