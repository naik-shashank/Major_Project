# DeepDetect Backend — Technical Documentation

## Overview
DeepDetect is an HTTP backend that ingests user-uploaded images, forwards them to a deepfake-detection model API, stores the image in Cloudinary, and persists a summary of the request to MongoDB for user dashboards and quotas. Payments via Razorpay enable upgrading user quotas and provisioning API keys for partner access.

### Key features
- User signup/login with JWT-based session auth
- API Key issuance and verification for partner integrations
- Image upload via Multer (in-memory) and storage in Cloudinary
- Deepfake detection via external Model API (HTTP)
- Quota tracking, last 5 request history, and usage stats per user
- Razorpay order creation and payment verification to increase quota

### Tech stack
- Runtime: Node.js, Express
- Database: MongoDB (Mongoose)
- Storage: Cloudinary (images)
- Auth: JWT (sessions), signed API keys (partners)
- Upload: Multer (memoryStorage)
- HTTP client: Axios
- Payments: Razorpay
- Config: dotenv

---

## Project Structure
```
backend/
├─ server.js
├─ package.json
├─ conf.env               # Local env vars (do not commit in production)
├─ controllers/
│  ├─ deefpake_controller.js
│  ├─ user_controller.js
│  └─ paymentController.js
├─ router/
│  ├─ deepfake_router.js
│  ├─ user_router.js
│  └─ payment_router.js
├─ models/
│  └─ user_model.js
└─ utils/
   ├─ cloudinary.js
   ├─ Img_Upload_Rem.js
   └─ jwt&key.js
```

---

## Setup & Run
1) Install dependencies
```
npm install
```

2) Configure environment variables (in `conf.env` or your process manager):
```
DATABASE_URI=...
PORT=...
JWT_SECRET=...
API_KEY_SECRET=...
RAZORPAY_KEY_ID=...
RAZORPAY_KEY_SECRET=...
CLOUD_NAME=...
CLOUDINARY_API_KEY=...
CLOUDINARY_API_SECRET=...
MODEL_URI=http://127.0.0.1:8000   # Example: your model server base URL
```

3) Start the dev server
```
npm run start
```

The server listens on `PORT`.

---

## Server and Middleware
`server.js` wires up:
- dotenv config
- MongoDB connection
- CORS
- Express JSON parser
- Multer memoryStorage globally (single field `image`)
- Routers

```js
// server.js (excerpt)


const upload = multer({ storage: multer.memoryStorage() });

app.use(express.json())
app.use(upload.single("image"))

app.use("/api/predict", require("./router/deepfake_router"))
app.use("/api/user", require("./router/user_router"))
app.use("/api/payment", require('./router/payment_router'))
```

Production tip:
- Configure a strict CORS allowlist; remove the duplicate `app.use(cors())` calls.
- Scope Multer to prediction routes only and add file size/type validation.

---

## Authentication & Authorization
`utils/jwt&key.js` implements:
- Session JWTs for user authentication
- API Keys as signed JWTs for partner access (payload includes `type: "API_KEY"`)

### Session JWTs
- Generated via `generateAuthToken(userId)` (expires in 100 days)
- Middleware `verifyAuthToken` expects `Authorization: Bearer <JWT>`; sets `req.user` if valid

### API Keys
- Generated via `generateApiKey(userId)` (expires in 30 days) on successful payment
- Middleware `verifyApiKey` expects `Authorization: Bearer <API_KEY>`; validates `type` and user

Production tip:
- Check `user.apiKeyActive` in `verifyApiKey` to allow revocation.

---

## Data Model
`models/user_model.js`:
- User credentials (hashed passwords)
- API key state (key string, active flag)
- Usage counters (`apiUsageCount`, `totalRemaining`)
- Last 5 request history (image URL, file name, date, result, confidence)

Password hashing and verification:
```js
// user_model.js (excerpt)
sch.pre("save", async function (next) {
  if (!this.isModified("password")) return next();
  this.password = await bcrypt.hash(this.password, 10);
  next();
});

sch.methods.comparePassword = async function (candidatePassword) {
  return bcrypt.compare(candidatePassword, this.password);
};
```

Capped history and storage control:
```js
// user_model.js (excerpt)
sch.methods.addRequest = async function (requestData, attempts) {
  this.apiUsageCount++;
  this.totalRemaining = attempts;

  if (this.lastRequests.length >= 5) {
    const arr = this.lastRequests.shift(); // Remove oldest
    await removeImg(arr.imageUrl);         // Delete Cloudinary asset
  }

  this.lastRequests.push(requestData);
  this.lastRequestAt = new Date();
  await this.save();
};
```

---

## Cloudinary Integration
`utils/cloudinary.js` configures Cloudinary client using env vars. `utils/Img_Upload_Rem.js` implements upload via `upload_stream` and deletion via `uploader.destroy`.

```js
// Img_Upload_Rem.js (excerpt)
exports.uploadToCloudinary = (buffer) => {
  return new Promise((resolve, reject) => {
    const uploadStream = cloudinary.uploader.upload_stream(
      { folder: "drivers", resource_type: "image" },
      (error, result) => {
        if (error) reject(error);
        else resolve(result);
      }
    );
    uploadStream.end(buffer);
  });
};
```

---

## Prediction Pipeline (End-to-End)
Endpoints are in `router/deepfake_router.js`; core logic in `controllers/deefpake_controller.js`.

### Sequence
1) Client sends `multipart/form-data` with `image` field
2) Multer parses form; image buffer available at `req.file.buffer`
3) `verifyAuthToken` or `verifyApiKey` authorizes the caller
4) Check user quota (`totalRemaining`)
5) Build FormData and `POST` to `${MODEL_URI}/predict/` with the image buffer
6) Upload the original image to Cloudinary; get `secure_url`
7) Normalize/model response, update `remaining_attempts`
8) Persist the request to the user document (capped at last 5; delete oldest Cloudinary asset)
9) Respond with `{ prediction, confidence, remaining_attempts }`

### Router
```js
// router/deepfake_router.js (excerpt)
router.route("/").post(auth.verifyAuthToken, predict)
router.route("/api-key").get(auth.verifyApiKey, predict) // Consider POST
```

### Controller core
```js
// deefpake_controller.js (excerpt)
if (!req.file) {
  return res.status(400).json({ error: "No image uploaded!" });
}

const id = req.user._id
const user = await User.findById(id);
let attempts = user.totalRemaining
if (attempts <= 0) return res.status(402).json({ status: "fail", data: "No free attempts avilabe, Please Upgrade" })

// Build form-data for model
const formData = new FormData();
formData.append("file", req.file.buffer, {
  filename: req.file.originalname,
  contentType: req.file.mimetype,
});

const model_uri = process.env.MODEL_URI || "http://127.0.0.1:8000"
const response = await axios.post(`${model_uri}/predict/`, formData, {
  headers: { ...formData.getHeaders() },
  // timeout: 10000, // Recommended
});

// Upload image to Cloudinary
const result = await uploadToCloudinary(req.file.buffer);

let res_data = response.data
if (res_data.prediction === "Fake") res_data.confidence = 10 - res_data.confidence
res_data.confidence = Math.floor(res_data.confidence * 100) / 10;
res_data.remaining_attempts = --attempts

const req_obj = {
  imageUrl: result.secure_url,
  fileName: req.file.originalname,
  result: res_data.prediction,
  confidence: res_data.confidence
}
await user.addRequest(req_obj, attempts)

res.status(200).json(res_data)
```

---

## User Flows

### Signup / Login / Dashboard
- `POST /api/user/signup` → creates user, returns session JWT
- `POST /api/user/login` → returns session JWT
- `GET /api/user/dashboard` → requires JWT; returns api_key, usage stats, last requests

### Predict
- `POST /api/predict` → requires JWT; `multipart/form-data` with `image`
- `GET /api/predict/api-key` → requires API Key; currently a GET but should be POST for file upload

### Payments
- `POST /api/payment/orders` → create Razorpay order for amount
- `POST /api/payment/verify` → verify payment, generate/activate API key, increase quota

---

## API Reference
Base URL: `http://localhost:<PORT>`

### Auth
- Signup: `POST /api/user/signup`
  - Body: `{ "name": string, "email": string, "pass": string }`
  - 200: `{ status, data, jwt }`
- Login: `POST /api/user/login`
  - Body: `{ "email": string, "pass": string }`
  - 200: `{ status, data, jwt }`
- Dashboard: `GET /api/user/dashboard`
  - Headers: `Authorization: Bearer <JWT>`
  - 200: `{ api_key, total_api_calls, totalRemaining, lastRequestAt, history }`

### Prediction
- Predict (JWT): `POST /api/predict`
  - Headers: `Authorization: Bearer <JWT>`
  - Form: `image=@/path/to/image.jpg`
  - 200: `{ prediction, confidence, remaining_attempts }`
  - Errors: `400` (no image), `402` (no attempts), `500/504` (upstream)
- Predict (API Key): `GET /api/predict/api-key`
  - Headers: `Authorization: Bearer <API_KEY>`
  - Note: Switch to `POST` with multipart for practical use

### Payments
- Create order: `POST /api/payment/orders`
  - Headers: `Authorization: Bearer <JWT>`
  - Body: `{ amount: number, currency?: "INR" }`
  - 200: `{ success, id, currency, amount }`
- Verify payment: `POST /api/payment/verify`
  - Headers: `Authorization: Bearer <JWT>`
  - Body: `{ paymentId: string, plan: "pro", amount: number }`
  - 200: `{ success, message }` (also updates quota/api key)

---

## cURL Examples
Replace placeholders with real values.

```bash
# Signup
curl -X POST http://localhost:{{PORT}}/api/user/signup \
  -H "Content-Type: application/json" \
  -d '{"name":"Alice","email":"alice@example.com","pass":"strongpass"}'

# Login
curl -X POST http://localhost:{{PORT}}/api/user/login \
  -H "Content-Type: application/json" \
  -d '{"email":"alice@example.com","pass":"strongpass"}'

# Predict with JWT
curl -X POST http://localhost:{{PORT}}/api/predict \
  -H "Authorization: Bearer {{JWT}}" \
  -F "image=@/absolute/path/to/image.jpg"

# Create payment order
curl -X POST http://localhost:{{PORT}}/api/payment/orders \
  -H "Authorization: Bearer {{JWT}}" \
  -H "Content-Type: application/json" \
  -d '{"amount": 199.0}'

# Verify payment
curl -X POST http://localhost:{{PORT}}/api/payment/verify \
  -H "Authorization: Bearer {{JWT}}" \
  -H "Content-Type: application/json" \
  -d '{"paymentId":"pay_123","plan":"pro","amount":199.0}'
```

---

## Error Handling & Status Codes
- 400: Invalid inputs (e.g., missing image)
- 401: Unauthorized (invalid/missing JWT or API key)
- 402: No remaining attempts (note: 402 is reserved; consider 403/429)
- 500: Internal errors (e.g., token verification failures)
- 504: Model API timeouts (set axios `timeout` to catch)

---

## Security & Production Considerations
- Secrets: do not commit env files; rotate `JWT_SECRET`/`API_KEY_SECRET` regularly
- CORS: use a strict origin allowlist in production
- Uploads: add Multer limits (e.g., `fileSize: 5MB`) and a `fileFilter` for image mimes
- API Keys: check `apiKeyActive` in `verifyApiKey` to allow revocation
- Rate limiting: add `express-rate-limit` on auth/predict routes
- Validation: schema-based validation (zod/joi) for bodies/headers
- Observability: structured logs, request IDs, metrics (p95/p99) for model API
- Data retention: confirm that “last 5 requests” policy meets compliance

---

## Performance & Scalability
- Memory: `memoryStorage` avoids disk I/O but uses RAM; set size limits and consider streaming to Cloudinary
- Upstream reliability: set timeouts and retries with backoff for the model API; consider a circuit breaker
- Horizontal scale: stateless app; scale behind a load balancer; managed MongoDB; Cloudinary is externalized

---

## Payments Flow
- `createOrder`: creates a Razorpay order in paise; returns order data to client
- `verifyPayment`: fetches payment by ID, validates status and amount; on success:
  - Generates API key if absent, activates it
  - Increments `totalRemaining` according to plan

```js
// paymentController.js (verify excerpt)
let inc = 0;
if (plan === "pro") inc = 50; // adjust as needed

const id = req.user._id
const user = await User.findById(id);

if (user.api_key == null) {
  const token = generateApiKey(id)
  user.api_key = token
}

user.apiKeyActive = true
user.totalRemaining = user.totalRemaining + inc
await user.save()
```

---

## Improvements (Concrete Action Items)
- Change `/api/predict/api-key` to `POST` and apply `upload.single("image")` on that route
- Add Multer `limits.fileSize` and a `fileFilter` to restrict JPEG/PNG; scope Multer to prediction routes
- Enforce `user.apiKeyActive` check in `verifyApiKey`
- Add axios timeouts and better upstream error mapping
- Remove duplicate `app.use(cors())` and use a strict allowlist
- Add validation middleware (e.g., zod) and rate limiting

---

## Interview Q&A (Talking Points)
- Why `memoryStorage` with Multer?
  - Reduces disk I/O and lets me forward the buffer directly to the model API and Cloudinary. I mitigate memory risk with file size limits and MIME checks; for larger files I’d stream.

- How are endpoints secured?
  - JWT for user sessions; signed API keys for partners. Middlewares verify tokens and attach `req.user`. API keys include a `type` field and are tied to a user, so they can be revoked.

- How do you enforce quotas?
  - `totalRemaining` on user; decrement per prediction; block when `<= 0`. Also track `apiUsageCount` and timestamps for dashboards.

- How do you control storage costs?
  - Keep only the last 5 requests; when adding the 6th, remove the oldest record and delete its Cloudinary asset (`uploader.destroy`).

- What if the model API is slow or down?
  - Set client timeouts (e.g., 10s), return 504 on timeout, 500 on errors. Add retries with backoff for transient failures; consider a circuit breaker.

- Why signed JWTs for API keys instead of random tokens?
  - Compact, stateless validation with embedded claims (type/permissions). Still tracked in DB to enable activation flags and dashboards.

- Why Cloudinary for images?
  - Provides CDN, transformations, and lifecycle management out of the box—faster to market and cost-efficient.

- What would you improve first?
  - Scope Multer to routes; add validation and size/type limits; fix API-key predict method to POST; add axios timeouts; rate limit sensitive routes; check `apiKeyActive` on API key verification.

---

## License
Proprietary — adjust as needed.
