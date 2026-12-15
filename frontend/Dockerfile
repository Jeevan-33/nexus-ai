# Development image only. Production images come in Phase 11.
FROM node:24.22.1-alpine
WORKDIR /srv/frontend
RUN chown node:node /srv/frontend
USER node
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci
COPY --chown=node:node . .
# Inside the container it listens on all interfaces; compose publishes to 127.0.0.1 only
CMD ["npm", "run", "dev", "--", "--host", "0.0.0.0"]
