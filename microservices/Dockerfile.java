# syntax=docker/dockerfile:1
FROM maven:3.9-eclipse-temurin-17 AS builder
ARG MODULE
WORKDIR /src
COPY demo /demo
COPY ${MODULE}/pom.xml .
COPY ${MODULE}/src src
RUN --mount=type=cache,target=/root/.m2/repository,sharing=locked mvn -B package
FROM eclipse-temurin:17-jre-jammy
WORKDIR /app
# A restarted container disappears from DNS for a moment. Java would remember that failure for 10 s.
RUN printf 'networkaddress.cache.ttl=5\nnetworkaddress.cache.negative.ttl=1\n' > dns.security
COPY --from=builder /src/target/app.jar /app/service.jar
USER 10001
ENTRYPOINT ["java","-XX:MaxRAMPercentage=60","-Djava.security.properties=/app/dns.security","-jar","service.jar"]
