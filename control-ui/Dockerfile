FROM node:22.12.0-alpine AS build
WORKDIR /app

COPY control-ui/package*.json ./
RUN if [ -f package-lock.json ]; then npm ci; else npm install; fi

COPY control-ui/ ./

ARG VITE_CONTROL_API_ENABLED=true
ARG VITE_CONTROL_API_BASE_URL=
ARG VITE_CONTROL_API_KEY=
ARG VITE_CONTROL_API_TOKENS=false
ENV VITE_CONTROL_API_ENABLED=$VITE_CONTROL_API_ENABLED
ENV VITE_CONTROL_API_BASE_URL=$VITE_CONTROL_API_BASE_URL
ENV VITE_CONTROL_API_KEY=$VITE_CONTROL_API_KEY
ENV VITE_CONTROL_API_TOKENS=$VITE_CONTROL_API_TOKENS

RUN npm run build

FROM nginx:1.27-alpine

COPY control-ui/docker/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html

EXPOSE 5174
CMD ["nginx", "-g", "daemon off;"]
