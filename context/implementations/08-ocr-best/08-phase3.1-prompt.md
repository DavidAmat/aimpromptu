# Phase 3.1: the prompt of the user (2026-12-07)

The user's words, as written in the chat of the session that planned Phase 3.1. Never edit this file. The plan is
[`08-plan-phase-3.1.md`](08-plan-phase-3.1.md).

## Message 1

So far, I have had one orchestrator orchestrating Phase 3, and some iterations we did to improve it. [The final report of Phase 3 followed:
1 534 crops, 3 795 accepted samples; baseline07 on val accuracy 0.329, intra-muestra 0.786, notas 0.910.]

So far, I am not very happy about the results, in the sense that it seems that all the improvements and everything only offer a very small
percentage of enhancement about accuracy, intra muestra, notas. So my guidelines in spanish for you are:

"Tú eres un orquestador más sabio, con más capacidad de pensamiento, y quiero que seas y tengas un pensamiento crítico y entiendas ahora mismo
qué estamos haciendo mal. Es decir, por qué nuestro dataset tiene tantos errores, por qué es tan común ahora mismo encontrar en los reportes
ejemplos como http://192.168.0.112:8099/08/runs/baseline07-val-final/val/report.html#s-grupos--fusas-y-semifusas donde hay muchos errores en
rojo, entender muy bien de dónde vienen esos errores, si son tan críticos. Dar un poco de permisividad a la hora de hacer estas evaluaciones en
rojo. Hay cosas que no son críticas, hay cosas que sí que son críticas. Entender un poco mejor si las métricas son representativas de lo que
realmente estamos intentando hacer, el valor que tiene realmente de un compás con muchísimas notas: si nos equivocamos solo con una pequeña cosa
que nos es importante, ¿hasta qué punto consideramos que es un error? Entender un poco el modelo actual: por qué está fallando, por qué este
método mixto que tenemos no está funcionando del todo bien. Buscar un poco en internet si hay algún modelo que sea así, intermedio, mediano,
por ejemplo "GPT Sol 6.2 en low thinking" desde OpenCode (@context/guidelines/guideline-my-ai-subscriptions.md) ver si puede ayudar si no
gastamos mucho consumption de esto. Ver si sería una buena manera de ayudarnos en el dataset con las componentes visuales que vienen con las
hints de OCR. Ver varios diferentes tipos de prompt, ver cómo actúa. Quizá la anotación que utilizamos es un poco fuzzy. Quizá hay que hacer
una nueva anotación. Es decir, hay mucho más que analizar que lo que ha hecho el agente hasta ahora. Puedes ver sus notas de implementación y
ser muy crítico con ellas, porque, como ya has visto, las métricas que estamos viendo en la tabla de accuracy, entre muestra y notas, no son
muy buenas. Sí que es verdad que el de notas es alto, pero idealmente, notas, me gustaría estar casi al 99, 100%. Es decir, es muy crítico
para mí que, con el sistema de OCR, que solo tiene que entender qué son las notas o las blancas o las redondas o las negras o las corcheras,
todo el tipo de figuras que todos siempre tienen una misma forma, aunque sean más grandes, más pequeñas, de adorno, lo que sea, nos sepa
identificar bien estas notas en un 9% de los casos. Quiero hacer foco en estas áreas donde veas que lo estamos haciendo mal, y sea un poco más
crítico:
- Entender nuevas ideas.
- Intentar buscar en internet maneras de mejorar nuestro algoritmo de OCR.
- Maneras de cómo mejorar el prompting de nuestro AI agent.
- Hacer el método mixto mucho más robusto.
- Mejorar la anotación para que se entiendan mejor para los agentes.
- Utilizar menos tokens para estos agentes mixtos y que sea mucho más barato. Hacer esta request, es decir, hay mucho por hacer y quizá en una
  sesión no tengas suficiente. Entonces, yo lo que te propongo es: haz un plan de implementación ahora mismo para una fase nueva que le
  llamaremos

Phase 3.1. Esta fase, tú vas a hacer ahora el plan de implementación y vas a redactar lo que te he dicho. Los vas a organizar en diferentes
fases y diferentes maneras de intentar abordar ese problema e intentar mejorar lo actual. También me gustaría mejorar la eficiencia del modelo
de OCR para que sea más rápido o que ocupe menos memoria, utilizar menos CPU. Todo esto, siempre con el trade-off de: prefiero mucha accuracy
primero, luego, si podemos optimizar más el tema de costos, token usage o GPU usage, o tiempo de ejecución, mejor, pero lo primero es que
funcione bien. Entonces, este plan de implementación va a seguir el estándar de @context/guidelines/guideline-implementation-plans.md y
hablando conmigo usando @context/guidelines/guideline-communication-style.md. La interacción aquí conmigo va a ser mínima porque yo no voy a
hacer casi nada de intervenciones ni decisiones. Tú vas a organizar la investigación, y cada orchestrator de cada fase va a ser el que haga las
decisiones. Solamente me vas a usar en casos muy críticos que me necesites.

Entonces, no hace falta que me digas todo lo que estás haciendo, con una o dos frases de resumen. Si me lo resumes bien y entiendo bien qué
estás haciendo a alto nivel, ya me es suficiente, pero necesito estas frases. Necesito que me digas, para cada fase:
- lo que está intentando hacer
- cómo lo está intentando hacer
- a alto nivel, los resultados que va viendo
- si va viendo mejoras
- si no, si lo descarta
- si abre una nueva línea de investigación porque ve mejoras Todo esto comunicado de una forma breve.

Redacta el plan de implementacion 3.1 en ingles (recuerda que los agentes, entre ellos, y todas las implementaciones, cómo piensan y tal,
tienen que ser en inglés.)

## Message 2

Verás que también ha empezado la fase 4 y tenemos una fase 4B, en la que creo que también implementamos esto en método mixto. Yo lo he puesto
todo esto en la fase 3.1, pero, por favor, incorpora también todos los learnings que hemos tenido de esa fase 4, de forma que esa fase 4B quede
totalmente reemplazada por esa fase 3.1. Es decir, que cuando terminemos todo esto y hayamos validado, y damos el OK a "Generar otra vez las
predicciones de todo el dataset y ver las métricas finales después de todas estas mejoras", tengamos que solo hacer la fase 5.
