FROM node:24-alpine AS build

WORKDIR /app

RUN apk add --no-cache curl

COPY package.json package-lock.json ./
RUN npm ci

COPY . .
RUN npm run flags

ARG VITE_API_URL=
ENV VITE_API_URL=$VITE_API_URL
# Optional: public site key for the local airdrop demo link on /widget-demo.
# Leave empty in production, where /demo/* is blocked.
ARG VITE_DEMO_SITEKEY=
ENV VITE_DEMO_SITEKEY=$VITE_DEMO_SITEKEY

RUN npm run build

FROM nginx:1.30-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 80

HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=5 \
    CMD wget -qO- http://127.0.0.1/ > /dev/null || exit 1
