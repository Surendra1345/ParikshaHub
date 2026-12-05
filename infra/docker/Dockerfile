FROM node:24-alpine AS source
WORKDIR /app
COPY package.json package-lock.json ./
COPY packages packages
COPY services services

FROM source AS test
RUN npm ci
COPY tsconfig.json eslint.config.js ./
CMD ["npm", "run", "check"]

FROM source AS runtime
RUN npm ci --omit=dev && npm cache clean --force
ENV NODE_ENV=production
USER node
