# PrescribeX app (plan T04.1): built once, served with `vite preview` (doctor sign-in with PILOT_MODE=1).
# The app's file "backend" writes records to prescribex-app/backend/data: a Docker volume, never in the image.
FROM node:20-slim AS build
WORKDIR /app/prescribex-app
COPY prescribex-app/package.json prescribex-app/package-lock.json ./
RUN npm ci
COPY prescribex-app/ ./
RUN npm run build

FROM node:20-slim
WORKDIR /app/prescribex-app
ENV NODE_ENV=production
COPY --from=build /app/prescribex-app ./
RUN mkdir -p backend/data /app/pilot && chown -R node /app
USER node
EXPOSE 4173
CMD ["npx", "vite", "preview", "--host", "0.0.0.0", "--port", "4173", "--strictPort"]
