# One image for the gateway and every backend service; Compose chooses which one runs.
FROM node:24-alpine AS source
WORKDIR /app
COPY backend/package.json backend/package-lock.json ./
COPY backend/src src

FROM source AS test
RUN npm ci
COPY backend/tsconfig.json backend/eslint.config.js ./
COPY backend/tests tests
CMD ["npm", "run", "check"]

FROM source AS runtime
RUN npm ci --omit=dev && npm cache clean --force
ENV NODE_ENV=production
USER node
