"""Canal TÉLÉPHONE : même cœur que le chat, avec la voix autour.

Appel entrant -> transcription (voix -> texte) -> Conversation.repondre()
             -> synthèse vocale (texte -> voix) -> patient

TODO (étape 7) :
- choisir le fournisseur : Twilio + transcription + synthèse, ou une
  plateforme tout-en-un (Vapi, Retell…) ;
- adapter l'oral : phrases courtes, répétition des chiffres
  (« 14 sur 9, c'est bien ça ? »), gestion des interruptions ;
- en cas de niveau rouge : message 144 (112 depuis l'étranger) puis transfert vers un humain.
"""
