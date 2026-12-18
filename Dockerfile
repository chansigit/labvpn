FROM alpine:3.22
RUN apk add --no-cache curl gcc musl-dev make autoconf automake libevent-dev libevent-static linux-headers python3 openssh-client openssh-server tmux
RUN apk add --no-cache patch perl
