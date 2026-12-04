# Context

Read context/implementations/08-ocr-best/08-plan.md and context/implementations/08-ocr-best/08-prompt.md especially guidelines on how to communicate with me.

You will be the orchestrator of this new round of improvements.
In this case, we have collected several pages of your `http://192.168.0.112:8100/compases` server that you spin up with some examples of the dataset. I haven't been able to go through all the 1,000-and-something examples, but I stopped there because I see a lot of worrying patterns that you may take a look at.

Your job is to take a look at the samples that I mark as wrong and the explanation that I gave in Spanish.

Overall, I also give you here a highlighted summary of all the things that worry me that I think that you are currently missing. One of the reasons why maybe you are missing them is because you used Sonnet 5.5 as the AI model that translated these examples, what I want you to do is for the wrong ones use Opus 5.5 and also be able to modify the prompt so that we accept or we are more eager to detect the common failures that we have, and also the rendering logic we currently have is very limited, and it's also failing on some cases. I noted everything down below so you can take a look:

# Notas

En general la geometria deberia intentar ser parecida a la original
Tu dejas mucho espacio en el renderizado de grupos y no es fidedigno con el espacio del grupo de la partitura original. 

## Ejemplos de espaciado demasiado grande en tu renderizado

- schumman__piano_works_4__p0131__l1__c1 (grupos de 4 los haces demasiado grandes)

## Notas de adorno

En general deben estar mas cerca de las notas en si a la cual en la partitura original estan más pegadas. ahora mismo pones demasiado espacio en blanco entre la nota de adorno y la nota siguiente cuando en las partituras originales las notas de adorno estan casi pegadas a la nota principal que afectan

En casos en los que dentro del adorno haya alteraciones (becuadros, sostenidos, bemoles) o la nota principal que afecten tenga alteraciones, tendrás que hacer la alteracion mas pequeña y el adorno mas pegado, de forma que se vean bien, primero va el adorno y luego las alteraciones de la nota principal y luego la nota principal.

Asegúrate siempre de ver las muestras que están mal, comentarios como "notas pequeñas" significa que hay muchas veces que tú las renderizas como notas normales y deberían ser pequeñas porque en la original no son igual de grandes que las notas grandes que aparecen en ese compás. Es muy fácil comparar el tamaño de las notas y es lo que deberías hacer para dictaminar si son grandes o pequeñas.  

ejemplos:
- schumman__piano_works_2__p0128__l1__c5
- beethoven__sonatas_32__p0361__l1__c1

## Vigila los palos que cortan otras notas

Ejemplo:
- chopin__archive__ballades__p0010__l1__c3: hay un palo vertical de la primera nota de un grupo de corcheas que corta la elipse de la siguiente nota del grupo de corcheas

## 3 lineas de pentagramas

Lo vamos a permitir y vamos a permitir intersecciones cruzadas, es decir, grupos que pertenezcan a las dos. Ahora mismo hay muchas veces que están bien las notas. Simplemente falta que aceptes esta funcionalidad. 

## Armaduras

Siguen habiendo problemas en determinar la armadura correcta de esa línea y cambios de armadura en medio de línea. Tenemos que mejorarlo y hay una serie de muestras en las que te has equivocado en esto y hay que corregirlo. 



# Task

I don't want you to rerun all the samples because we are running out of tokens in this session. What I want you to do is to create a specific URL inside this server for the errors. Whenever you have corrected them, re-render only the error cases, and I will be able to review them. Once there, we can then be sure that our logic is correct.

Then I am not sure if we have a quick way to spot, on the remaining examples that we have not reviewed yet, the class of each example or the kind of characteristics that each sample covers. It would be great if we can identify those because we mean that we should be able to rerun them, and we should do the effort of trying using Sonnet 5.5 with the corrections of the prompt on the failures that we have seen that it has done, and be able to see if it's capable enough then to provide better results than the ones we have seen. But don't launch this until I give you the okay.
1. I need to review the corrected examples and see that they are okay.
2. You will create another URL to show me some punctual examples. You can do it in 4 or 5 examples that you run with Sonnet 5.5 about similar cases of the samples that we have, not yet reviewed manually.
3. You run them and supervise them with Opus 5.5, and ensure that the prompt of Sonnet 5.5 is the best one and leads to no errors.
4. You can tell me then how many samples will get affected by this relabeling or this rerunning.
5. I will make the decision of rerunning them with Sonnet 5.5 or not, or maybe running some of them with Opus 5.5. That depends a lot on our subscription percentage left.

To solve the errors of the existing problems, you must:
1. Launch individual Opus 5.5 agents.
2. Read all of the negative comments and all of the explanations that I made.
3. Try to group the samples into groups because there are some casuistics that are common.
4. Create one new Opus 5.5 subagent for each casuistic. This way, it will be specialized on solving that problem. Then we can group together all the subagents' learnings and fixes and try to run again with either Sonnet or Opus to see, on some of those passages, if we get better. Then we provide the corrected versions, and then we provide the user the numbers of the remaining ones that need to be relabeled.

